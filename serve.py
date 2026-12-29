"""Run the loopback editing server: python3 serve.py (not used by GitHub Pages)."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json, re, os, tempfile, threading

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "index.html"
PATTERN = re.compile(r'const SEED\s*=\s*')
ORIGINS = {"http://127.0.0.1:8765", "http://localhost:8765"}
HOSTS = {"127.0.0.1:8765", "localhost:8765"}
LOCK = threading.Lock()

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        if self.path != "/__reading_edit":
            return self.send_error(404)
        if self.headers.get("Host") not in HOSTS or self.headers.get("Origin") not in ORIGINS:
            return self.send_error(403)
        if self.headers.get_content_type() != "application/json":
            return self.send_error(415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                return self.send_error(413)
            patch = json.loads(self.rfile.read(length))
            if set(patch) != {"id", "key", "value"}:
                return self.send_error(400)
            key, value = patch["key"], patch["value"]
            if key == "read":
                if type(value) is not bool:
                    return self.send_error(400)
            elif key in {"takeaways", "notes", "comments"}:
                if not isinstance(value, str) or len(value) > 50_000:
                    return self.send_error(400)
            else:
                return self.send_error(400)
            with LOCK:
                src = INDEX.read_text()
                match = PATTERN.search(src)
                entries, consumed = json.JSONDecoder().raw_decode(src[match.end():])
                end = match.end() + consumed
                if src[end:end+1] != ';':
                    return self.send_error(500, 'Invalid SEED boundary')
                entry = next((e for e in entries if e["id"] == patch["id"]), None)
                if entry is None:
                    return self.send_error(404)
                if key == "comments":
                    entry["notes"] = value
                    entry["takeaways"] = ""
                else:
                    entry[key] = value
                # Escape HTML script terminators so user notes never become executable markup.
                serialized = json.dumps(entries, indent=2, ensure_ascii=False).replace("<", "\\u003c")
                updated = src[:match.start()] + "const SEED = " + serialized + ";" + src[end+1:]
                fd, temp = tempfile.mkstemp(dir=ROOT, prefix=".reading-edit-", suffix=".tmp")
                try:
                    with os.fdopen(fd, "w") as out:
                        out.write(updated)
                    os.chmod(temp, INDEX.stat().st_mode & 0o777)
                    os.replace(temp, INDEX)
                finally:
                    if os.path.exists(temp):
                        os.unlink(temp)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"saved":true}')
        except (ValueError, KeyError, TypeError, AttributeError):
            self.send_error(400)
        except OSError:
            self.send_error(500, "Could not save the local source")

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
