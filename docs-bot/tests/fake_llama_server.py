"""Stand-in for llama.cpp's llama-server, used to test the PowerShell scripts.

Accepts the same flags we pass (unknown ones are ignored), serves /health,
/v1/embeddings (with --embeddings) or /v1/chat/completions, and checks
--api-key like the real server.
"""

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import FakeLLM

parser = argparse.ArgumentParser()
parser.add_argument("-m", required=True)
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, required=True)
parser.add_argument("--embeddings", action="store_true")
parser.add_argument("--api-key")
args, _ = parser.parse_known_args()
fake = FakeLLM(dim=64)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, {"status": "ok"}) if self.path == "/health" else self._send(404, {})

    def do_POST(self):
        if args.api_key and self.headers.get("Authorization") != f"Bearer {args.api_key}":
            return self._send(401, {"error": "invalid api key"})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings" and args.embeddings:
            inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
            vectors = fake.embed(inputs)
            return self._send(200, {"data": [
                {"index": i, "embedding": v} for i, v in enumerate(vectors)
            ]})
        if self.path == "/v1/chat/completions" and not args.embeddings:
            prompt = body["messages"][-1]["content"]
            title = re.search(r"^\[1\] (.+)$", prompt, re.M).group(1)
            reply = f"<think>checking sources</think>Stub answer from {title} [1]."
            return self._send(200, {"choices": [{"message": {"content": reply}}]})
        self._send(404, {"error": "not served here"})


ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
