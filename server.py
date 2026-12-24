#!/usr/bin/env python3
"""Unified Ledger Hub: combines Antigravity, ChatGPT Codex, and Claude Code into one live desk."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import json
import queue
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8770
HEARTBEAT_SECONDS = 15.0
POLL_INTERVAL_SECONDS = 1.5

SCRIPT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
PARSERS_DIR = SCRIPT_DIR / "parsers"

STATIC_ASSETS = {
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

HTML_ROUTES = {"/", "/index.html", "/all", "/antigravity", "/codex", "/claude"}


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {file_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _norm_antigravity(ev: dict[str, Any]) -> dict[str, Any]:
    inp = int(ev.get("input") or 0)
    cached = int(ev.get("cached") or 0)
    output = int(ev.get("output") or 0)
    total = int(ev.get("total") or (inp + cached + output))
    return {
        "uid": f"antigravity:{ev['conv']}:{ev['step']}",
        "provider": "antigravity",
        "conv": str(ev["conv"]),
        "label": str(ev.get("label") or ev["conv"][:8]),
        "step": int(ev["step"]),
        "ts": float(ev["ts"]),
        "model": str(ev.get("model") or "unknown"),
        "input": inp,
        "cw_5m": 0,
        "cw_1h": 0,
        "cached": cached,
        "output": output,
        "sub_out": 0,
        "sub_out_kind": "",
        "total_input": inp + cached,
        "total": total,
        "subagent": False,
    }


def _norm_codex(ev: dict[str, Any]) -> dict[str, Any]:
    inp = int(ev.get("input") or 0)
    cached = int(ev.get("cached") or 0)
    output = int(ev.get("output") or 0)
    reas = int(ev.get("reasoning") or 0)
    ti = int(ev.get("total_input") or (inp + cached))
    total = int(ev.get("total") or (ti + output))
    return {
        "uid": f"codex:{ev['conv']}:{ev['step']}",
        "provider": "codex",
        "conv": str(ev["conv"]),
        "label": str(ev.get("label") or ev["conv"][:8]),
        "step": int(ev["step"]),
        "ts": float(ev["ts"]),
        "model": str(ev.get("model") or "unknown"),
        "input": inp,
        "cw_5m": 0,
        "cw_1h": 0,
        "cached": cached,
        "output": output,
        "sub_out": reas,
        "sub_out_kind": "reas",
        "total_input": ti,
        "total": total,
        "subagent": False,
    }


def _norm_claude(ev: dict[str, Any]) -> dict[str, Any]:
    inp = int(ev.get("input") or 0)
    cw5 = int(ev.get("cw_5m") or 0)
    cw1h = int(ev.get("cw_1h") or 0)
    cached = int(ev.get("cached") or 0)
    output = int(ev.get("output") or 0)
    think = int(ev.get("thinking") or 0)
    total = int(ev.get("total") or (inp + cw5 + cw1h + cached + output))
    mid = str(ev.get("mid") or f"{ev['conv']}:{ev['step']}")
    return {
        "uid": f"claude:{mid}",
        "provider": "claude",
        "conv": str(ev["conv"]),
        "label": str(ev.get("label") or ev["conv"][:8]),
        "step": int(ev["step"]),
        "ts": float(ev["ts"]),
        "model": str(ev.get("model") or "unknown"),
        "input": inp,
        "cw_5m": cw5,
        "cw_1h": cw1h,
        "cached": cached,
        "output": output,
        "sub_out": think,
        "sub_out_kind": "think",
        "total_input": inp + cw5 + cw1h + cached,
        "total": total,
        "subagent": bool(ev.get("subagent")),
    }


class UnifiedHub:
    """Composes the three provider stores without duplicating parser logic."""

    def __init__(self, brain_dir: Path, codex_dir: Path, claude_dir: Path) -> None:
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[dict[str, Any] | None]] = set()

        ag_mod = _load_module("ag_parser_mod", PARSERS_DIR / "antigravity.py")
        cx_mod = _load_module("cx_parser_mod", PARSERS_DIR / "codex.py")
        cl_mod = _load_module("cl_parser_mod", PARSERS_DIR / "claude.py")

        self.stores = {
            "antigravity": (ag_mod.TokenStore(brain_dir), _norm_antigravity, brain_dir),
            "codex": (cx_mod.CodexStore(codex_dir), _norm_codex, codex_dir),
            "claude": (cl_mod.ClaudeStore(claude_dir), _norm_claude, claude_dir),
        }

    def initial_scan(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for name, (store, _norm, path) in self.stores.items():
            if path.is_dir():
                store.scan_once(broadcast=False)
                counts[name] = len(store.snapshot()["events"])
            else:
                counts[name] = 0
        return counts

    def stop(self) -> None:
        self._stop_event.set()
        for store, _norm, _path in self.stores.values():
            store.stop()
        with self._lock:
            for q in list(self._subscribers):
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass

    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    def subscribe(self) -> queue.Queue[dict[str, Any] | None]:
        q: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=4096)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any] | None]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _broadcast(self, ev: dict[str, Any]) -> None:
        dead: list[queue.Queue[dict[str, Any] | None]] = []
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:
                dead.append(q)
        if dead:
            with self._lock:
                for q in dead:
                    self._subscribers.discard(q)

    def start_watchers(self) -> None:
        for name, (store, norm_fn, _path) in self.stores.items():
            sub_q = store.subscribe()

            def _relay(q=sub_q, fn=norm_fn, pname=name) -> None:
                while not self._stop_event.is_set():
                    try:
                        raw = q.get(timeout=1.0)
                    except queue.Empty:
                        continue
                    if raw is None:
                        break
                    try:
                        self._broadcast(fn(raw))
                    except Exception as exc:
                        print(f"[relay:{pname}] error: {exc}", file=sys.stderr, flush=True)

            def _watch(s=store, pname=name) -> None:
                while not self._stop_event.wait(POLL_INTERVAL_SECONDS):
                    try:
                        s.scan_once(broadcast=True)
                    except Exception as exc:
                        print(f"[watch:{pname}] error: {exc}", file=sys.stderr, flush=True)

            threading.Thread(target=_relay, name=f"relay-{name}", daemon=True).start()
            threading.Thread(target=_watch, name=f"watch-{name}", daemon=True).start()

    def snapshot(self) -> dict[str, Any]:
        all_events: list[dict[str, Any]] = []
        sources: dict[str, Any] = {}
        codex_rate_limits = None
        claude_cost_meta = None
        claude_session_cost_states: dict[str, Any] = {}

        for name, (store, norm_fn, path) in self.stores.items():
            snap = store.snapshot()
            evs = [norm_fn(e) for e in snap["events"]]
            all_events.extend(evs)
            sources[name] = {
                "path": str(snap.get("watch_dir") or path),
                "exists": path.is_dir(),
                "calls": len(evs),
                "sessions": len(snap.get("conversations") or []),
            }
            if name == "codex":
                codex_rate_limits = snap.get("rate_limits")
                sources[name]["skipped_zero_split"] = snap.get("skipped_imported_total_only", 0)
            elif name == "claude":
                claude_cost_meta = snap.get("cost_meta")
                sources[name]["skipped_synthetic"] = snap.get("skipped_synthetic", 0)
                for c in snap.get("conversations") or []:
                    if c.get("cost_state"):
                        claude_session_cost_states[c["conv"]] = c["cost_state"]

        all_events.sort(key=lambda e: (e["ts"], e["provider"], e["conv"], e["step"]))

        return {
            "generated_at": time.time(),
            "events": all_events,
            "sources": sources,
            "codex_rate_limits": codex_rate_limits,
            "claude_cost_meta": claude_cost_meta,
            "claude_session_cost_states": claude_session_cost_states,
        }


def make_handler(hub: UnifiedHub):
    class HubHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

        def do_GET(self) -> None:
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path in HTML_ROUTES:
                try:
                    html = (SCRIPT_DIR / "index.html").read_bytes()
                except OSError as exc:
                    self._send_bytes(500, "text/plain; charset=utf-8", f"Missing index.html: {exc}".encode("utf-8"))
                    return
                self._send_bytes(200, "text/html; charset=utf-8", html)
                return

            if path in STATIC_ASSETS:
                filename, content_type = STATIC_ASSETS[path]
                try:
                    body = (SCRIPT_DIR / filename).read_bytes()
                except OSError as exc:
                    self._send_bytes(404, "text/plain; charset=utf-8", f"Missing {filename}: {exc}".encode("utf-8"))
                    return
                self._send_bytes(200, content_type, body)
                return

            if path == "/api/snapshot":
                payload = json.dumps(hub.snapshot(), separators=(",", ":")).encode("utf-8")
                self._send_bytes(200, "application/json; charset=utf-8", payload)
                return

            if path == "/api/stream":
                self._handle_sse()
                return

            if path == "/favicon.ico":
                self._send_bytes(204, "image/x-icon", b"")
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not found")

        def _handle_sse(self) -> None:
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return

            q = hub.subscribe()
            try:
                while not hub.is_stopped():
                    try:
                        ev = q.get(timeout=HEARTBEAT_SECONDS)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue
                    if ev is None:
                        break
                    self.wfile.write(("data: " + json.dumps(ev, separators=(",", ":")) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                hub.unsubscribe(q)

    return HubHandler


def parse_args() -> argparse.Namespace:
    home = Path.home()
    parser = argparse.ArgumentParser(description="Unified live token ledger hub for Antigravity, Codex, and Claude Code.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--brain", type=Path, default=home / ".gemini" / "antigravity" / "brain")
    parser.add_argument("--codex", type=Path, default=home / ".codex")
    parser.add_argument("--claude", type=Path, default=home / ".claude")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    hub = UnifiedHub(
        brain_dir=args.brain.expanduser().resolve(),
        codex_dir=args.codex.expanduser().resolve(),
        claude_dir=args.claude.expanduser().resolve(),
    )

    t0 = time.perf_counter()
    counts = hub.initial_scan()
    elapsed = time.perf_counter() - t0
    hub.start_watchers()

    try:
        server = ThreadingHTTPServer((args.host, args.port), make_handler(hub))
    except OSError as exc:
        print(f"ERROR: Could not bind {args.host}:{args.port} - {exc}", file=sys.stderr, flush=True)
        return 1
    server.daemon_threads = True

    def _stop(_sig: int, _frame: Any) -> None:
        hub.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()

    try:
        signal.signal(signal.SIGTERM, _stop)
    except (ValueError, AttributeError):
        pass

    total = sum(counts.values())
    print(f"Unified Ledger Hub running at http://{args.host}:{args.port}/", flush=True)
    print(
        f"Loaded {total} exact calls (antigravity={counts['antigravity']}, codex={counts['codex']}, claude={counts['claude']}) in {elapsed:.2f}s.",
        flush=True,
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nShutting down...", flush=True)
    finally:
        hub.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
