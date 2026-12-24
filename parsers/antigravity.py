#!/usr/bin/env python3
"""Local live web dashboard server for exact Antigravity token usage."""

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
DEFAULT_PORT = 8765
POLL_INTERVAL_SECONDS = 1.0
HEARTBEAT_SECONDS = 15.0
MAX_LABEL_LEN = 60

USER_REQUEST_RE = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.DOTALL | re.IGNORECASE)
WHITESPACE_RE = re.compile(r"\s+")
INDEX_HTML_PATH = Path(__file__).resolve().parent / "index.html"
STATIC_DIR = Path(__file__).resolve().parent
STATIC_ASSETS = {
    "/tokens.css": ("tokens.css", "text/css; charset=utf-8"),
    "/base.css": ("base.css", "text/css; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


def parse_iso_timestamp(value: Any) -> float | None:
    """Parse an ISO-8601 timestamp string (typically UTC with 'Z') to epoch seconds."""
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
    """Convert a JSON numeric value to int, returning None if invalid."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def extract_label(content: Any) -> str | None:
    """Extract a concise conversation label from a USER_INPUT content field."""
    if not isinstance(content, str) or not content.strip():
        return None
    match = USER_REQUEST_RE.search(content)
    text = match.group(1) if match else content
    text = WHITESPACE_RE.sub(" ", text).strip()
    if not text:
        return None
    if len(text) > MAX_LABEL_LEN:
        return text[: MAX_LABEL_LEN - 3].rstrip() + "..."
    return text


class TokenStore:
    """Thread-safe store of exact per-step token events with SSE fan-out."""

    def __init__(self, brain_dir: Path) -> None:
        self.brain_dir = brain_dir
        self._lock = threading.Lock()
        self._events: list[dict[str, Any]] = []
        self._seen: set[tuple[str, int]] = set()
        self._labels: dict[str, str] = {}
        self._subscribers: set[queue.Queue[dict[str, Any] | None]] = set()
        self._file_states: dict[Path, tuple[int, bytes]] = {}
        self._stop_event = threading.Event()

    def stop(self) -> None:
        """Signal background watcher and SSE streams to stop cleanly."""
        self._stop_event.set()
        with self._lock:
            for q in list(self._subscribers):
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass

    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    def wait(self, seconds: float) -> bool:
        return self._stop_event.wait(seconds)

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

    def _discover_files(self) -> list[tuple[str, Path]]:
        if not self.brain_dir.is_dir():
            return []
        found: list[tuple[str, Path]] = []
        try:
            with os.scandir(self.brain_dir) as entries:
                for entry in entries:
                    if not entry.is_dir():
                        continue
                    transcript = (
                        Path(entry.path) / ".system_generated" / "logs" / "transcript.jsonl"
                    )
                    if transcript.is_file():
                        found.append((entry.name, transcript))
        except OSError:
            return []
        return found

    def scan_once(self, broadcast: bool = True) -> int:
        """Scan all transcript.jsonl files incrementally. Returns new event count."""
        files = self._discover_files()
        new_events_all: list[dict[str, Any]] = []

        for conv_id, path in files:
            try:
                size = path.stat().st_size
            except OSError:
                continue

            offset, remainder = self._file_states.get(path, (0, b""))
            if size < offset:
                # File truncated or replaced: restart from byte 0; dedupe guards counts.
                offset = 0
                remainder = b""
            elif size == offset:
                continue

            try:
                with open(path, "rb") as fh:
                    fh.seek(offset)
                    chunk = fh.read()
            except OSError:
                continue

            if not chunk:
                continue

            new_offset = offset + len(chunk)
            data = remainder + chunk
            lines = data.split(b"\n")
            remainder = lines.pop()  # Keep incomplete trailing line until newline arrives.
            self._file_states[path] = (new_offset, remainder)

            parsed_events: list[dict[str, Any]] = []
            discovered_label: str | None = None

            for raw_line in lines:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    line = raw_line.decode("utf-8", errors="replace")
                    obj = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if not isinstance(obj, dict):
                    continue

                rec_type = obj.get("type")
                if rec_type == "USER_INPUT":
                    if discovered_label is None and conv_id not in self._labels:
                        candidate = extract_label(obj.get("content"))
                        if candidate:
                            discovered_label = candidate
                    continue

                if rec_type != "PLANNER_RESPONSE" or "input_tokens" not in obj:
                    continue

                step = to_int(obj.get("step_index"))
                ts = parse_iso_timestamp(obj.get("created_at"))
                inp = to_int(obj.get("input_tokens"))
                if step is None or ts is None or inp is None:
                    continue
                cached = to_int(obj.get("cache_read_tokens"))
                output = to_int(obj.get("output_tokens"))
                cached_val = max(0, cached) if cached is not None else 0
                output_val = max(0, output) if output is not None else 0
                inp_val = max(0, inp)
                total_val = inp_val + cached_val + output_val

                model_raw = obj.get("model")
                model = str(model_raw).strip() if model_raw else "unknown"
                if not model:
                    model = "unknown"

                parsed_events.append(
                    {
                        "conv": conv_id,
                        "step": step,
                        "ts": ts,
                        "model": model,
                        "input": inp_val,
                        "cached": cached_val,
                        "output": output_val,
                        "total": total_val,
                    }
                )

            if not parsed_events and discovered_label is None:
                continue

            with self._lock:
                if discovered_label and conv_id not in self._labels:
                    self._labels[conv_id] = discovered_label
                    # Backfill label onto any already-stored events for this conversation.
                    for existing in self._events:
                        if existing["conv"] == conv_id:
                            existing["label"] = discovered_label

                label = self._labels.get(conv_id, conv_id[:8])
                added_for_conv: list[dict[str, Any]] = []
                for ev in parsed_events:
                    key = (ev["conv"], ev["step"])
                    if key in self._seen:
                        continue
                    self._seen.add(key)
                    ev["label"] = label
                    self._events.append(ev)
                    added_for_conv.append(ev)

                if added_for_conv:
                    new_events_all.extend(added_for_conv)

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

        events_copy.sort(key=lambda e: (e["ts"], e["conv"], e["step"]))

        grand = {"steps": 0, "input": 0, "cached": 0, "output": 0, "total": 0}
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
            grand["output"] += ev["output"]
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
                    "total": 0,
                    "first_ts": ev["ts"],
                    "last_ts": ev["ts"],
                }
                by_conv[conv] = c
            c["steps"] += 1
            c["input"] += ev["input"]
            c["cached"] += ev["cached"]
            c["output"] += ev["output"]
            c["total"] += ev["total"]
            if ev["ts"] < c["first_ts"]:
                c["first_ts"] = ev["ts"]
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
                    "total": 0,
                }
                by_model[model] = m
            m["steps"] += 1
            m["input"] += ev["input"]
            m["cached"] += ev["cached"]
            m["output"] += ev["output"]
            m["total"] += ev["total"]

        conversations = []
        for c in by_conv.values():
            c.pop("_model_set", None)
            conversations.append(c)
        conversations.sort(key=lambda x: x["last_ts"], reverse=True)

        models = sorted(by_model.values(), key=lambda x: x["total"], reverse=True)

        return {
            "generated_at": time.time(),
            "watch_dir": str(self.brain_dir),
            "events": events_copy,
            "totals": grand,
            "conversations": conversations,
            "models": models,
        }


def make_handler(store: TokenStore, index_path: Path):
    class DashboardHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Suppress noisy per-request logs.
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
            parsed = urlparse(self.path)
            path = parsed.path

            if path in ("/", "/index.html"):
                try:
                    html = index_path.read_bytes()
                except OSError as exc:
                    self._send_bytes(500, "text/plain; charset=utf-8", f"Missing index.html: {exc}".encode("utf-8"))
                    return
                self._send_bytes(200, "text/html; charset=utf-8", html)
                return

            if path in STATIC_ASSETS:
                filename, content_type = STATIC_ASSETS[path]
                asset_path = STATIC_DIR / filename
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
    default_brain = Path.home() / ".gemini" / "antigravity" / "brain"
    parser = argparse.ArgumentParser(
        description="Serve a live local dashboard of exact Antigravity token usage."
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind address (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port (default: {DEFAULT_PORT})")
    parser.add_argument(
        "--brain",
        type=Path,
        default=default_brain,
        help=f"Antigravity brain directory (default: {default_brain})",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    brain_dir = args.brain.expanduser().resolve()

    if not INDEX_HTML_PATH.is_file():
        print(f"ERROR: index.html not found at {INDEX_HTML_PATH}", file=sys.stderr, flush=True)
        return 1

    store = TokenStore(brain_dir)
    initial_count = store.scan_once(broadcast=False)
    snap = store.snapshot()
    conv_count = len(snap["conversations"])

    handler_cls = make_handler(store, INDEX_HTML_PATH)
    try:
        server = ThreadingHTTPServer((args.host, args.port), handler_cls)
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

    watcher = threading.Thread(target=store.watch_loop, name="transcript-watcher", daemon=True)
    watcher.start()

    url = f"http://{args.host}:{args.port}/"
    print(f"Antigravity Token Meter running at {url}", flush=True)
    print(f"Watching: {brain_dir}", flush=True)
    print(f"Loaded {initial_count} steps across {conv_count} conversations.", flush=True)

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
