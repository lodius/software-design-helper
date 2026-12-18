"""Loopback-only HTTP interface for the requirements review pilot."""

import json
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from review_engine import MAX_DOCUMENT, ReviewError, check_ollama, compare_requirements, extract_requirements, get_document, render_markdown, review
from knowledge import add_documents, delete_documents, list_documents
from review_history import delete_review, list_reviews, load_review, save_review


ROOT = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(32)
MAX_REQUEST_BYTES = 1_500_000


class Handler(BaseHTTPRequestHandler):
    def send_content(self, status, content_type, data):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json_response(self, status, value):
        self.send_content(status, "application/json; charset=utf-8", json.dumps(value).encode("utf-8"))

    def do_GET(self):
        if self.headers.get("Host") not in ("127.0.0.1:8765", "localhost:8765"):
            self.send_error(403)
            return
        files = {"/": ("index.html", "text/html; charset=utf-8"),
                 "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                 "/style.css": ("style.css", "text/css; charset=utf-8")}
        if self.path == "/api/session":
            self.json_response(200, {"token": TOKEN})
        elif self.path in files:
            name, content_type = files[self.path]
            self.send_content(200, content_type, (ROOT / "web" / name).read_bytes())
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get("Host") not in ("127.0.0.1:8765", "localhost:8765"):
            self.send_error(403)
            return
        if self.path not in (
            "/api/review", "/api/markdown", "/api/check-ollama", "/api/requirements", "/api/requirements/compare",
            "/api/knowledge/list", "/api/knowledge/add", "/api/knowledge/delete", "/api/review-history/list",
            "/api/review-history/save", "/api/review-history/load", "/api/review-history/delete",
        ):
            self.send_error(404)
            return
        if not secrets.compare_digest(self.headers.get("X-Review-Token", ""), TOKEN):
            self.json_response(403, {"error": "Invalid session token."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size <= 0 or size > MAX_REQUEST_BYTES:
                raise ReviewError("Invalid request size.")
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/review":
                result = review(payload)
            elif self.path == "/api/check-ollama":
                if not isinstance(payload, dict):
                    raise ReviewError("Request must be a JSON object.")
                result = check_ollama(payload.get("ollama_url", ""), payload.get("model"))
            elif self.path == "/api/requirements":
                document = get_document(payload, "Requirements", MAX_DOCUMENT)
                result = {"requirements": extract_requirements(document["text"])}
            elif self.path == "/api/requirements/compare":
                if not isinstance(payload, dict):
                    raise ReviewError("Request must be a JSON object.")
                previous = get_document(payload.get("previous"), "Previous requirements", MAX_DOCUMENT)
                current = get_document(payload.get("current"), "Requirements", MAX_DOCUMENT)
                result = compare_requirements(previous["text"], current["text"])
            elif self.path == "/api/knowledge/list":
                result = {"documents": list_documents(payload.get("project"))}
            elif self.path == "/api/knowledge/add":
                result = {"documents": add_documents(payload.get("project"), payload.get("documents"))}
            elif self.path == "/api/knowledge/delete":
                result = {"documents": delete_documents(payload.get("project"), payload.get("ids"))}
            elif self.path == "/api/review-history/list":
                if not isinstance(payload, dict):
                    raise ReviewError("Request must be a JSON object.")
                result = {"reviews": list_reviews()}
            elif self.path == "/api/review-history/save":
                if not isinstance(payload, dict):
                    raise ReviewError("Request must be a JSON object.")
                result = save_review(payload.get("report"))
            elif self.path == "/api/review-history/load":
                if not isinstance(payload, dict):
                    raise ReviewError("Request must be a JSON object.")
                result = {"report": load_review(payload.get("id"))}
            elif self.path == "/api/review-history/delete":
                if not isinstance(payload, dict):
                    raise ReviewError("Request must be a JSON object.")
                delete_review(payload.get("id"))
                result = {"deleted": True}
            else:
                result = {"markdown": render_markdown(payload)}
            self.json_response(200, result)
        except (ReviewError, json.JSONDecodeError, UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
            self.json_response(400, {"error": str(exc)})
        except (sqlite3.Error, OSError) as exc:
            self.log_error("Local storage error: %s", exc)
            self.json_response(500, {"error": "Local storage error: {}".format(exc)})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("Open http://127.0.0.1:8765/ (press Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
