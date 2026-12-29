import sys
from http.server import BaseHTTPRequestHandler as B, ThreadingHTTPServer as S
port, code = int(sys.argv[1]), int(sys.argv[2])
class H(B):
    protocol_version = "HTTP/1.1"
    def do_GET(self):
        hc = self.path == "/healthz"
        self.send_response(code if hc else 200)
        if not (hc and code == 204): self.send_header("Content-Length", "0")
        self.end_headers()
    def log_message(self, *a): pass
S(("127.0.0.1", port), H).serve_forever()
