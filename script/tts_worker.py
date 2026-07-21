#!/usr/bin/env python3
"""Local, single-job Qwen3-TTS PCM streaming worker."""

import argparse
import base64
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock

import numpy as np
from mlx_audio.tts.utils import load_model
from mlx_audio.utils import load_audio

DEFAULT_SNAPSHOT = Path.home() / ".cache/huggingface/hub/models--mlx-community--Qwen3-TTS-12Hz-0.6B-Base-bf16/snapshots/1eccf1cb2519b5a4e8a95b5f0544f3303568164f"
DEFAULT_REFERENCE_AUDIO = Path.home() / "Library/Application Support/sh.voicebox.app/profiles/d0c61f13-9754-4946-8829-c3902ed5b3e2/d394c866-0dfd-48a7-ab23-d08c2b264e47.wav"
DEFAULT_REFERENCE_TEXT = "Die Leute wollen reisen, genau so wie sie fressen und saufen wollen. Ja? Das wird früher passieren als gedacht. Aber, zuerst muss man Corona"
MAX_TEXT_LENGTH = 5_000


def pcm16(audio):
    return (np.clip(np.asarray(audio), -1, 1) * 32767).astype("<i2").tobytes()


class Worker:
    def __init__(self, snapshot, reference_audio, reference_text):
        self.model = load_model(snapshot)
        self.reference_audio = load_audio(str(reference_audio), sample_rate=self.model.sample_rate)
        self.reference_text = reference_text
        self.busy = Lock()
        self.cancelled = Event()
        # Populate MLX's ICL cache once; normal requests reuse the encoded voice prompt.
        for _ in self.model.generate(text="Ready.", ref_audio=self.reference_audio, ref_text=self.reference_text, lang_code="german", stream=True, streaming_interval=0.32):
            pass

    def generate(self, text):
        return self.model.generate(text=text, ref_audio=self.reference_audio, ref_text=self.reference_text, lang_code="auto", stream=True, streaming_interval=0.32)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    worker = None

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ready":true}\n')

    def do_POST(self):
        if self.path == "/cancel":
            self.worker.cancelled.set()
            self.send_response(204)
            self.end_headers()
            return
        if self.path != "/synthesize":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            text = json.loads(self.rfile.read(length))["text"].strip()
            if not text or len(text) > MAX_TEXT_LENGTH:
                raise ValueError(f"text must be 1..{MAX_TEXT_LENGTH} characters")
        except (KeyError, ValueError, json.JSONDecodeError) as error:
            self.send_error(400, str(error))
            return
        if not self.worker.busy.acquire(blocking=False):
            self.send_error(409, "Another generation is already running")
            return

        self.worker.cancelled.clear()
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.emit({"type": "started"})
            self.emit({"type": "format", "sample_rate": self.worker.model.sample_rate})
            for sequence, result in enumerate(self.worker.generate(text)):
                if self.worker.cancelled.is_set():
                    self.emit({"type": "cancelled"})
                    return
                self.emit({"type": "pcm", "sequence": sequence, "data": base64.b64encode(pcm16(result.audio)).decode()})
            self.emit({"type": "cancelled" if self.worker.cancelled.is_set() else "complete"})
        except (BrokenPipeError, ConnectionResetError):
            pass  # Rails cancelled by closing its stream.
        except Exception as error:
            try:
                self.emit({"type": "error", "message": str(error)})
            except (BrokenPipeError, ConnectionResetError):
                pass
        finally:
            self.worker.busy.release()

    def emit(self, event):
        self.wfile.write(json.dumps(event, separators=(",", ":")).encode() + b"\n")
        self.wfile.flush()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5056)
    parser.add_argument("--snapshot", type=Path, default=Path(os.environ.get("TTS_SNAPSHOT", DEFAULT_SNAPSHOT)))
    parser.add_argument("--reference-audio", type=Path, default=Path(os.environ.get("TTS_REFERENCE_AUDIO", DEFAULT_REFERENCE_AUDIO)))
    parser.add_argument("--reference-text", default=os.environ.get("TTS_REFERENCE_TEXT", DEFAULT_REFERENCE_TEXT))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        assert np.frombuffer(pcm16(np.array([-1.0, 0.0, 1.0])), dtype="<i2").tolist() == [-32767, 0, 32767]
        print("pcm16 check passed")
        return
    if not args.snapshot.is_dir() or not args.reference_audio.is_file():
        raise SystemExit("Cached model snapshot or Investmentpunk reference WAV is missing")
    Handler.worker = Worker(args.snapshot, args.reference_audio, args.reference_text)
    print(f"Ready: {Handler.worker.model.sample_rate} Hz PCM", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
