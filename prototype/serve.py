"""Local-only preview; wraps the artifact fragment in a standards-mode document."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PAGE = Path(__file__).with_name("evidence-dossier.html")


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/evidence-dossier.html"):
            self.send_error(404)
            return
        content = (
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '</head><body>' + PAGE.read_text(encoding="utf-8") + '</body></html>'
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    print("Evidence Dossier preview: http://127.0.0.1:4173", flush=True)
    HTTPServer(("127.0.0.1", 4173), Preview).serve_forever()
