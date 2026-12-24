#!/usr/bin/env python3
"""Local live web dashboard server for exact Claude Code token usage."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import re
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8767
POLL_INTERVAL_SECONDS = 1.5
HEARTBEAT_SECONDS = 15.0
MAX_LABEL_LEN = 60

WHITESPACE_RE = re.compile(r"\s+")
SCRIPT_DIR = Path(__file__).resolve().parent
INDEX_HTML_PATH = SCRIPT_DIR / "index.html"
STATIC_ASSETS = {
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
MARKERS = (b'"assistant"', b'"custom-title"', b'"cost-state"', b'"user"')


def parse_iso_timestamp(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.timestamp()


def to_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, float):
        return max(0, int(value))
    return 0


def clean_label(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    cleaned = WHITESPACE_RE.sub(" ", text).strip()
    if not cleaned or cleaned.startswith("<"):
        return None
    if len(cleaned) > MAX_LABEL_LEN:
        return cleaned[: MAX_LABEL_LEN - 3].rstrip() + "..."
    return cleaned


def extract_user_text(message: Any) -> str | None:
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if isinstance(content, str):
        return clean_label(content)
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                cand = clean_label(part.get("text"))
                if cand:
                    return cand
    return None


class ClaudeStore:
    """Thread-safe streaming parser for Claude Code project JSONL logs with SSE fan-out."""

    def __init__(self, claude_dir: Path) -> None:
        self.claude_dir = claude_dir
        self._lock = threading.Lock()
        # Deduped by message.id; keep snapshot with highest output_tokens.
        self._by_mid: dict[str, dict[str, Any]] = {}
        self._custom_titles: dict[str, str] = {}
        self._user_titles: dict[str, str] = {}
        # Latest cost-state per sessionId (excluding subagent files).
        self._cost_states: dict[str, dict[str, Any]] = {}
        self._file_states: dict[Path, dict[str, Any]] = {}
        self._subscribers: set[queue.Queue[dict[str, Any] | None]] = set()
        self._skipped_synthetic: int = 0
        self._seen_synthetic: set[str] = set()
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            for q in list(self._subscribers):
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass

    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    def subscribe(self) -> queue.Queue[dict[str, Any] | None]:
        q: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=2048)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any] | None]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _broadcast(self, new_events: list[dict[str, Any]]) -> None:
        if not new_events:
            return
        dead: list[queue.Queue[dict[str, Any] | None]] = []
        for q in list(self._subscribers):
            for ev in new_events:
                try:
                    q.put_nowait(ev)
                except queue.Full:
                    dead.append(q)
                    break
        for q in dead:
            self._subscribers.discard(q)

    def _discover_files(self) -> list[Path]:
        proj_dir = self.claude_dir / "projects"
        if not proj_dir.is_dir():
            return []
        found: list[Path] = []
        for root, _dirs, files in os.walk(proj_dir):
            for name in files:
                if name.endswith(".jsonl"):
                    found.append(Path(root) / name)
        found.sort()
        return found

    def scan_once(self, broadcast: bool = True) -> int:
        files = self._discover_files()
        changed_events: list[dict[str, Any]] = []

        for path in files:
            try:
                size = path.stat().st_size
            except OSError:
                continue

            is_subagent = "subagents" in path.parts
            fallback_sid = path.parent.parent.name if is_subagent else path.stem
            st = self._file_states.get(path)
            if st is None:
                st = {
                    "offset": 0,
                    "remainder": b"",
                    "session_id": fallback_sid,
                    "is_subagent": is_subagent,
                    "step": 0,
                    "project": path.parent.name if not is_subagent else path.parent.parent.parent.name,
                }
                self._file_states[path] = st

            if size < st["offset"]:
                st["offset"] = 0
                st["remainder"] = b""
                st["step"] = 0
            elif size == st["offset"]:
                continue

            local_msgs: list[dict[str, Any]] = []
            local_titles: dict[str, str] = {}
            local_user_titles: dict[str, str] = {}
            local_costs: dict[str, dict[str, Any]] = {}
            local_synth: set[str] = set()

            try:
                with open(path, "rb") as fh:
                    fh.seek(st["offset"])
                    pos = st["offset"]
                    rem = st["remainder"]
                    while True:
                        raw_line = fh.readline()
                        if not raw_line:
                            break
                        pos += len(raw_line)
                        if not raw_line.endswith(b"\n"):
                            rem += raw_line
                            continue
                        full_line = rem + raw_line
                        rem = b""

                        if not any(m in full_line for m in MARKERS):
                            continue
                        line_s = full_line.strip()
                        if not line_s:
                            continue
                        try:
                            obj = json.loads(line_s.decode("utf-8", errors="replace"))
                        except (ValueError, TypeError):
                            continue
                        if not isinstance(obj, dict):
                            continue

                        rec_type = obj.get("type")
                        sid = obj.get("sessionId")
                        if isinstance(sid, str) and sid:
                            if not is_subagent:
                                st["session_id"] = sid
                        else:
                            sid = st["session_id"]

                        if rec_type == "custom-title":
                            ct = clean_label(obj.get("customTitle"))
                            if ct:
                                local_titles[sid] = ct
                            continue

                        if rec_type == "user":
                            if not is_subagent and sid not in local_user_titles and sid not in self._user_titles:
                                cand = extract_user_text(obj.get("message"))
                                if cand:
                                    local_user_titles[sid] = cand
                            continue

                        if rec_type == "cost-state":
                            if not is_subagent and isinstance(obj.get("totalCostUSD"), (int, float)):
                                local_costs[sid] = {
                                    "total_cost_usd": float(obj.get("totalCostUSD") or 0.0),
                                    "api_duration_ms": to_int(obj.get("totalAPIDuration")),
                                    "lines_added": to_int(obj.get("totalLinesAdded")),
                                    "lines_removed": to_int(obj.get("totalLinesRemoved")),
                                }
                            continue

                        if rec_type != "assistant":
                            continue

                        msg = obj.get("message")
                        if not isinstance(msg, dict):
                            continue
                        mid = msg.get("id")
                        usage = msg.get("usage")
                        model = str(msg.get("model") or "unknown").strip() or "unknown"
                        ts = parse_iso_timestamp(obj.get("timestamp"))
                        if not isinstance(mid, str) or not mid or not isinstance(usage, dict) or ts is None:
                            continue

                        if model == "<synthetic>":
                            local_synth.add(mid)
                            continue

                        inp = to_int(usage.get("input_tokens"))
                        cc_raw = to_int(usage.get("cache_creation_input_tokens"))
                        cc_obj = usage.get("cache_creation")
                        if isinstance(cc_obj, dict):
                            cw_5m = to_int(cc_obj.get("ephemeral_5m_input_tokens"))
                            cw_1h = to_int(cc_obj.get("ephemeral_1h_input_tokens"))
                            # Guard if ever cc_raw exceeds sub-buckets.
                            if cc_raw > cw_5m + cw_1h:
                                cw_5m += cc_raw - (cw_5m + cw_1h)
                        else:
                            cw_5m = cc_raw
                            cw_1h = 0
                        cr = to_int(usage.get("cache_read_input_tokens"))
                        out = to_int(usage.get("output_tokens"))
                        out_det = usage.get("output_tokens_details")
                        think = to_int(out_det.get("thinking_tokens")) if isinstance(out_det, dict) else 0
                        total = inp + cw_5m + cw_1h + cr + out

                        local_msgs.append(
                            {
                                "mid": mid,
                                "conv": sid,
                                "ts": ts,
                                "model": model,
                                "input": inp,
                                "cw_5m": cw_5m,
                                "cw_1h": cw_1h,
                                "cached": cr,
                                "output": out,
                                "thinking": think,
                                "total": total,
                                "subagent": is_subagent,
                            }
                        )

                    st["offset"] = pos
                    st["remainder"] = rem
            except OSError:
                continue

            if not local_msgs and not local_titles and not local_user_titles and not local_costs and not local_synth:
                continue

            with self._lock:
                self._seen_synthetic.update(local_synth)
                self._skipped_synthetic = len(self._seen_synthetic)
                self._custom_titles.update(local_titles)
                for k, v in local_user_titles.items():
                    if k not in self._user_titles:
                        self._user_titles[k] = v
                self._cost_states.update(local_costs)

                for ev in local_msgs:
                    mid = ev["mid"]
                    prev = self._by_mid.get(mid)
                    label = self._custom_titles.get(ev["conv"]) or self._user_titles.get(ev["conv"]) or ev["conv"][:8]
                    if prev is None:
                        st["step"] += 1
                        ev["step"] = st["step"]
                        ev["label"] = label
                        self._by_mid[mid] = ev
                        changed_events.append(ev)
                    elif ev["output"] > prev["output"] or ev["total"] > prev["total"]:
                        ev["step"] = prev["step"]
                        ev["label"] = label
                        self._by_mid[mid] = ev
                        changed_events.append(ev)

        if changed_events:
            changed_events.sort(key=lambda e: (e["ts"], e["conv"], e["step"]))
            if broadcast:
                with self._lock:
                    self._broadcast(changed_events)

        return len(changed_events)

    def watch_loop(self) -> None:
        while not self._stop_event.wait(POLL_INTERVAL_SECONDS):
            try:
                self.scan_once(broadcast=True)
            except Exception as exc:
                print(f"[watcher] error: {exc}", file=sys.stderr, flush=True)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            events_copy = [dict(ev) for ev in self._by_mid.values()]
            custom_t = dict(self._custom_titles)
            user_t = dict(self._user_titles)
            cs_copy = {k: dict(v) for k, v in self._cost_states.items()}
            skipped_synth = self._skipped_synthetic

        events_copy.sort(key=lambda e: (e["ts"], e["conv"], e["step"]))

        grand = {
            "steps": 0,
            "input": 0,
            "cw_5m": 0,
            "cw_1h": 0,
            "cached": 0,
            "output": 0,
            "thinking": 0,
            "total": 0,
        }
        by_conv: dict[str, dict[str, Any]] = {}
        by_model: dict[str, dict[str, Any]] = {}

        for ev in events_copy:
            conv = ev["conv"]
            label = custom_t.get(conv) or user_t.get(conv) or conv[:8]
            ev["label"] = label
            model = ev["model"]

            grand["steps"] += 1
            grand["input"] += ev["input"]
            grand["cw_5m"] += ev["cw_5m"]
            grand["cw_1h"] += ev["cw_1h"]
            grand["cached"] += ev["cached"]
            grand["output"] += ev["output"]
            grand["thinking"] += ev["thinking"]
            grand["total"] += ev["total"]

            c = by_conv.get(conv)
            if c is None:
                c = {
                    "conv": conv,
                    "label": label,
                    "models": [],
                    "_model_set": set(),
                    "steps": 0,
                    "input": 0,
                    "cw_5m": 0,
                    "cw_1h": 0,
                    "cached": 0,
                    "output": 0,
                    "thinking": 0,
                    "total": 0,
                    "last_ts": ev["ts"],
                    "cost_state": cs_copy.get(conv),
                }
                by_conv[conv] = c
            c["steps"] += 1
            c["input"] += ev["input"]
            c["cw_5m"] += ev["cw_5m"]
            c["cw_1h"] += ev["cw_1h"]
            c["cached"] += ev["cached"]
            c["output"] += ev["output"]
            c["thinking"] += ev["thinking"]
            c["total"] += ev["total"]
            if ev["ts"] > c["last_ts"]:
                c["last_ts"] = ev["ts"]
            if model not in c["_model_set"]:
                c["_model_set"].add(model)
                c["models"].append(model)

            m = by_model.get(model)
            if m is None:
                m = {
                    "model": model,
                    "steps": 0,
                    "input": 0,
                    "cw_5m": 0,
                    "cw_1h": 0,
                    "cached": 0,
                    "output": 0,
                    "thinking": 0,
                    "total": 0,
                }
                by_model[model] = m
            m["steps"] += 1
            m["input"] += ev["input"]
            m["cw_5m"] += ev["cw_5m"]
            m["cw_1h"] += ev["cw_1h"]
            m["cached"] += ev["cached"]
            m["output"] += ev["output"]
            m["thinking"] += ev["thinking"]
            m["total"] += ev["total"]

        conversations = []
        for c in by_conv.values():
            c.pop("_model_set", None)
            conversations.append(c)
        conversations.sort(key=lambda x: x["last_ts"], reverse=True)
        models = sorted(by_model.values(), key=lambda x: x["total"], reverse=True)

        meta = {
            "reported_usd_sum": sum(v["total_cost_usd"] for v in cs_copy.values()),
            "api_duration_ms": sum(v["api_duration_ms"] for v in cs_copy.values()),
            "lines_added": sum(v["lines_added"] for v in cs_copy.values()),
            "lines_removed": sum(v["lines_removed"] for v in cs_copy.values()),
            "sessions_with_cost_state": len(cs_copy),
        }

        return {
            "generated_at": time.time(),
            "watch_dir": str(self.claude_dir / "projects"),
            "events": events_copy,
            "totals": grand,
            "conversations": conversations,
            "models": models,
            "cost_meta": meta,
            "skipped_synthetic": skipped_synth,
        }


def make_handler(store: ClaudeStore):
    class DashboardHandler(BaseHTTPRequestHandler):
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
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                try:
                    html = INDEX_HTML_PATH.read_bytes()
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
                payload = json.dumps(store.snapshot(), separators=(",", ":")).encode("utf-8")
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

            q = store.subscribe()
            try:
                while not store.is_stopped():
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
                store.unsubscribe(q)

    return DashboardHandler


def parse_args() -> argparse.Namespace:
    default_claude = Path.home() / ".claude"
    parser = argparse.ArgumentParser(description="Serve a live local dashboard of exact Claude Code token usage.")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind address (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port (default: {DEFAULT_PORT})")
    parser.add_argument("--claude", type=Path, default=default_claude, help=f"Claude home directory (default: {default_claude})")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    claude_dir = args.claude.expanduser().resolve()
    if not INDEX_HTML_PATH.is_file():
        print(f"ERROR: index.html not found at {INDEX_HTML_PATH}", file=sys.stderr, flush=True)
        return 1

    store = ClaudeStore(claude_dir)
    t0 = time.perf_counter()
    initial_count = store.scan_once(broadcast=False)
    elapsed = time.perf_counter() - t0
    snap = store.snapshot()

    try:
        server = ThreadingHTTPServer((args.host, args.port), make_handler(store))
    except OSError as exc:
        print(f"ERROR: Could not bind {args.host}:{args.port} - {exc}", file=sys.stderr, flush=True)
        return 1
    server.daemon_threads = True

    def _request_stop(_signum: int, _frame: Any) -> None:
        store.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()

    try:
        signal.signal(signal.SIGTERM, _request_stop)
    except (ValueError, AttributeError):
        pass

    threading.Thread(target=store.watch_loop, name="claude-watcher", daemon=True).start()
    print(f"Claude Code Ledger running at http://{args.host}:{args.port}/", flush=True)
    print(f"Watching: {claude_dir / 'projects'}", flush=True)
    print(f"Loaded {initial_count} unique calls across {len(snap['conversations'])} sessions in {elapsed:.2f}s.", flush=True)

    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nShutting down...", flush=True)
    finally:
        store.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
