#!/usr/bin/env python3
"""Local live web dashboard server for exact ChatGPT Codex token usage."""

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
DEFAULT_PORT = 8766
POLL_INTERVAL_SECONDS = 1.5
HEARTBEAT_SECONDS = 15.0
MAX_LABEL_LEN = 60

WHITESPACE_RE = re.compile(r"\s+")
SCRIPT_DIR = Path(__file__).resolve().parent
INDEX_HTML_PATH = SCRIPT_DIR / "index.html"
STATIC_ASSETS = {
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}

# Fast byte-level pre-filters before calling json.loads on large rollout files (100MB+).
MARKERS = (b"token_count", b"turn_context", b"session_meta", b"user_message")


def parse_iso_timestamp(value: Any) -> float | None:
    """Parse an ISO-8601 UTC timestamp string (with optional fractional seconds) to epoch seconds."""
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


def to_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return None


def clean_label(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    cleaned = WHITESPACE_RE.sub(" ", text).strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_LABEL_LEN:
        return cleaned[: MAX_LABEL_LEN - 3].rstrip() + "..."
    return cleaned


class CodexStore:
    """Thread-safe incremental parser for Codex rollout JSONL logs with SSE fan-out."""

    def __init__(self, codex_dir: Path) -> None:
        self.codex_dir = codex_dir
        self._lock = threading.Lock()
        self._events: list[dict[str, Any]] = []
        self._seen: set[tuple[str, int, int, int, int, int]] = set()
        self._labels: dict[str, str] = {}
        self._index_labels: dict[str, str] = {}
        self._index_offset: int = 0
        self._index_rem: bytes = b""
        # Per-file state: {offset, remainder, session_id, cur_model, step_counter, first_user_label}
        self._file_states: dict[Path, dict[str, Any]] = {}
        self._subscribers: set[queue.Queue[dict[str, Any] | None]] = set()
        self._latest_rate_limits: dict[str, Any] | None = None
        self._latest_rl_ts: float = 0.0
        self._skipped_imported_total_only: int = 0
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

    def _scan_session_index(self) -> None:
        idx_path = self.codex_dir / "session_index.jsonl"
        if not idx_path.is_file():
            return
        try:
            size = idx_path.stat().st_size
        except OSError:
            return
        if size < self._index_offset:
            self._index_offset = 0
            self._index_rem = b""
        elif size == self._index_offset:
            return

        try:
            with open(idx_path, "rb") as fh:
                fh.seek(self._index_offset)
                chunk = fh.read()
        except OSError:
            return
        if not chunk:
            return

        self._index_offset += len(chunk)
        data = self._index_rem + chunk
        lines = data.split(b"\n")
        self._index_rem = lines.pop()

        updates: dict[str, str] = {}
        for raw in lines:
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw.decode("utf-8", errors="replace"))
            except (ValueError, TypeError):
                continue
            sid = obj.get("id")
            name = clean_label(obj.get("thread_name"))
            if isinstance(sid, str) and sid and name:
                updates[sid] = name

        if updates:
            with self._lock:
                self._index_labels.update(updates)
                for sid, name in updates.items():
                    self._labels[sid] = name
                for ev in self._events:
                    if ev["conv"] in updates:
                        ev["label"] = updates[ev["conv"]]

    def _discover_files(self) -> list[Path]:
        found: list[Path] = []
        sessions_dir = self.codex_dir / "sessions"
        if sessions_dir.is_dir():
            for root, _dirs, files in os.walk(sessions_dir):
                for name in files:
                    if name.endswith(".jsonl"):
                        found.append(Path(root) / name)
        archived_dir = self.codex_dir / "archived_sessions"
        if archived_dir.is_dir():
            try:
                for entry in os.scandir(archived_dir):
                    if entry.is_file() and entry.name.endswith(".jsonl"):
                        found.append(Path(entry.path))
            except OSError:
                pass
        found.sort()
        return found

    def _session_id_from_filename(self, path: Path) -> str:
        # rollout-2026-12-20T12-57-48-<uuid>.jsonl
        stem = path.stem
        if len(stem) >= 36:
            return stem[-36:]
        return stem

    def scan_once(self, broadcast: bool = True) -> int:
        """Stream new bytes from Codex rollout JSONL logs. Returns new event count."""
        self._scan_session_index()
        files = self._discover_files()
        new_events_all: list[dict[str, Any]] = []

        for path in files:
            try:
                size = path.stat().st_size
            except OSError:
                continue

            st = self._file_states.get(path)
            if st is None:
                st = {
                    "offset": 0,
                    "remainder": b"",
                    "session_id": self._session_id_from_filename(path),
                    "cur_model": "unknown",
                    "step": 0,
                    "user_label": None,
                    "archived": "archived_sessions" in path.parts,
                }
                self._file_states[path] = st

            if size < st["offset"]:
                st["offset"] = 0
                st["remainder"] = b""
                st["step"] = 0
            elif size == st["offset"]:
                continue

            parsed_events: list[dict[str, Any]] = []
            local_rl: dict[str, Any] | None = None
            local_rl_ts: float = 0.0
            skipped_here = 0

            # Stream line-by-line so 190MB+ rollouts never spike memory.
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

                        # Fast byte check skips huge tool-output / code-blob lines without JSON parsing.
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
                        payload = obj.get("payload")
                        if not isinstance(payload, dict):
                            continue

                        if rec_type == "session_meta":
                            sid = payload.get("id")
                            if isinstance(sid, str) and sid:
                                st["session_id"] = sid
                            if payload.get("model"):
                                st["cur_model"] = str(payload["model"]).strip() or "unknown"
                            continue

                        if rec_type == "turn_context":
                            m = payload.get("model")
                            if isinstance(m, str) and m.strip():
                                st["cur_model"] = m.strip()
                            continue

                        if rec_type != "event_msg":
                            continue

                        ptype = payload.get("type")
                        if ptype == "user_message":
                            if st["user_label"] is None:
                                cand = clean_label(payload.get("message"))
                                if cand:
                                    st["user_label"] = cand
                            continue

                        if ptype != "token_count":
                            continue

                        ts = parse_iso_timestamp(obj.get("timestamp"))
                        rl = payload.get("rate_limits")
                        if isinstance(rl, dict) and ts is not None and ts >= local_rl_ts:
                            local_rl_ts = ts
                            local_rl = rl

                        info = payload.get("info")
                        if not isinstance(info, dict) or ts is None:
                            continue

                        tu = info.get("total_token_usage")
                        lu = info.get("last_token_usage")
                        if not isinstance(tu, dict) or not isinstance(lu, dict):
                            continue

                        raw_in = max(0, to_int(lu.get("input_tokens")) or 0)
                        cached_in = max(0, to_int(lu.get("cached_input_tokens")) or 0)
                        cache_write = max(0, to_int(lu.get("cache_write_input_tokens")) or 0)
                        out_tok = max(0, to_int(lu.get("output_tokens")) or 0)
                        reas_tok = max(0, to_int(lu.get("reasoning_output_tokens")) or 0)
                        raw_total = max(0, to_int(lu.get("total_tokens")) or 0)

                        # Imported sessions and compaction records carry total_tokens with zero breakdown.
                        # Skip them without adding total_token_usage to _seen so adjacent real calls are kept.
                        if raw_in == 0 and cached_in == 0 and out_tok == 0 and raw_total > 0:
                            skipped_here += 1
                            continue

                        sid = st["session_id"]
                        dedupe_key = (
                            sid,
                            to_int(tu.get("input_tokens")) or 0,
                            to_int(tu.get("cached_input_tokens")) or 0,
                            to_int(tu.get("cache_write_input_tokens")) or 0,
                            to_int(tu.get("output_tokens")) or 0,
                            to_int(tu.get("total_tokens")) or 0,
                        )
                        if dedupe_key in self._seen:
                            continue

                        # Verified Codex arithmetic: input_tokens INCLUDES cached & cache_write;
                        # output_tokens INCLUDES reasoning_output_tokens.
                        uncached_in = max(0, raw_in - cached_in - cache_write)
                        total_tok = raw_in + out_tok
                        if total_tok == 0 and raw_total > 0:
                            total_tok = raw_total

                        st["step"] += 1
                        parsed_events.append(
                            {
                                "key": dedupe_key,
                                "conv": sid,
                                "step": st["step"],
                                "ts": ts,
                                "model": st["cur_model"],
                                "input": uncached_in,
                                "cached": cached_in,
                                "cache_write": cache_write,
                                "output": out_tok,
                                "reasoning": reas_tok,
                                "total_input": raw_in,
                                "total": total_tok,
                                "archived": st["archived"],
                            }
                        )

                    st["offset"] = pos
                    st["remainder"] = rem
            except OSError:
                continue

            if not parsed_events and local_rl is None and skipped_here == 0 and st["user_label"] is None:
                continue

            with self._lock:
                self._skipped_imported_total_only += skipped_here
                if local_rl is not None and local_rl_ts >= self._latest_rl_ts:
                    self._latest_rl_ts = local_rl_ts
                    self._latest_rate_limits = {
                        "recorded_at": local_rl_ts,
                        "plan_type": local_rl.get("plan_type"),
                        "primary": local_rl.get("primary"),
                        "secondary": local_rl.get("secondary"),
                    }

                sid = st["session_id"]
                if sid not in self._index_labels and st["user_label"] and sid not in self._labels:
                    self._labels[sid] = st["user_label"]
                    for existing in self._events:
                        if existing["conv"] == sid:
                            existing["label"] = st["user_label"]

                label = self._index_labels.get(sid) or self._labels.get(sid) or sid[:8]
                for ev in parsed_events:
                    dkey = ev.pop("key")
                    if dkey in self._seen:
                        continue
                    self._seen.add(dkey)
                    ev["label"] = label
                    self._events.append(ev)
                    new_events_all.append(ev)

        if new_events_all:
            new_events_all.sort(key=lambda e: (e["ts"], e["conv"], e["step"]))
            if broadcast:
                with self._lock:
                    self._broadcast(new_events_all)

        return len(new_events_all)

    def watch_loop(self) -> None:
        while not self._stop_event.wait(POLL_INTERVAL_SECONDS):
            try:
                self.scan_once(broadcast=True)
            except Exception as exc:
                print(f"[watcher] error: {exc}", file=sys.stderr, flush=True)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            labels_copy = dict(self._labels)
            events_copy = [dict(ev) for ev in self._events]
            rl_copy = dict(self._latest_rate_limits) if self._latest_rate_limits else None
            skipped_imported = self._skipped_imported_total_only

        events_copy.sort(key=lambda e: (e["ts"], e["conv"], e["step"]))

        grand = {
            "steps": 0,
            "input": 0,
            "cached": 0,
            "cache_write": 0,
            "output": 0,
            "reasoning": 0,
            "total": 0,
        }
        by_conv: dict[str, dict[str, Any]] = {}
        by_model: dict[str, dict[str, Any]] = {}

        for ev in events_copy:
            conv = ev["conv"]
            label = labels_copy.get(conv, conv[:8])
            ev["label"] = label
            model = ev["model"]

            grand["steps"] += 1
            grand["input"] += ev["input"]
            grand["cached"] += ev["cached"]
            grand["cache_write"] += ev["cache_write"]
            grand["output"] += ev["output"]
            grand["reasoning"] += ev["reasoning"]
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
                    "cached": 0,
                    "output": 0,
                    "reasoning": 0,
                    "total": 0,
                    "last_ts": ev["ts"],
                }
                by_conv[conv] = c
            c["steps"] += 1
            c["input"] += ev["input"]
            c["cached"] += ev["cached"]
            c["output"] += ev["output"]
            c["reasoning"] += ev["reasoning"]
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
                    "cached": 0,
                    "output": 0,
                    "reasoning": 0,
                    "total": 0,
                }
                by_model[model] = m
            m["steps"] += 1
            m["input"] += ev["input"]
            m["cached"] += ev["cached"]
            m["output"] += ev["output"]
            m["reasoning"] += ev["reasoning"]
            m["total"] += ev["total"]

        conversations = []
        for c in by_conv.values():
            c.pop("_model_set", None)
            conversations.append(c)
        conversations.sort(key=lambda x: x["last_ts"], reverse=True)
        models = sorted(by_model.values(), key=lambda x: x["total"], reverse=True)

        return {
            "generated_at": time.time(),
            "watch_dir": str(self.codex_dir),
            "events": events_copy,
            "totals": grand,
            "conversations": conversations,
            "models": models,
            "rate_limits": rl_copy,
            "skipped_imported_total_only": skipped_imported,
        }


def make_handler(store: CodexStore):
    class DashboardHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_bytes(
            self, status: int, content_type: str, body: bytes, extra_headers: dict[str, str] | None = None
        ) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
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
                asset_path = SCRIPT_DIR / filename
                try:
                    body = asset_path.read_bytes()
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
                    line = "data: " + json.dumps(ev, separators=(",", ":")) + "\n\n"
                    self.wfile.write(line.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                store.unsubscribe(q)

    return DashboardHandler


def parse_args() -> argparse.Namespace:
    default_codex = Path.home() / ".codex"
    parser = argparse.ArgumentParser(description="Serve a live local dashboard of exact Codex token usage.")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind address (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port (default: {DEFAULT_PORT})")
    parser.add_argument("--codex", type=Path, default=default_codex, help=f"Codex home directory (default: {default_codex})")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    codex_dir = args.codex.expanduser().resolve()
    if not INDEX_HTML_PATH.is_file():
        print(f"ERROR: index.html not found at {INDEX_HTML_PATH}", file=sys.stderr, flush=True)
        return 1

    store = CodexStore(codex_dir)
    t0 = time.perf_counter()
    initial_count = store.scan_once(broadcast=False)
    elapsed = time.perf_counter() - t0
    snap = store.snapshot()
    conv_count = len(snap["conversations"])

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

    watcher = threading.Thread(target=store.watch_loop, name="codex-watcher", daemon=True)
    watcher.start()

    url = f"http://{args.host}:{args.port}/"
    print(f"Codex Ledger running at {url}", flush=True)
    print(f"Watching: {codex_dir}", flush=True)
    print(f"Loaded {initial_count} calls across {conv_count} sessions in {elapsed:.2f}s.", flush=True)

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
