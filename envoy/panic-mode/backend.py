"""One backend: python3 backend.py PORT [WORKERS [shed]]

/          user traffic. Returns the app status.
/healthz   returns the health status.
/_set?health=503&app=500   changes them while it runs.

With WORKERS set, that many requests run at once and each takes 100 ms, so 3 workers means about 30 requests
a second. The rest wait in a queue. Health checks wait in the same queue, as they do
when an app serves both from one worker pool. Add "shed" to reject the extra requests with a 503 instead of
queueing them, and to answer health checks outside the queue.
"""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

port = int(sys.argv[1])
workers = int(sys.argv[2]) if len(sys.argv) > 2 else 0
shed = "shed" in sys.argv
slots = threading.Semaphore(workers) if workers else None
status = {"health": 200, "app": 200}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/_set":
            status.update({k: int(v) for k, v in parse_qsl(url.query)})
            code = 200
        else:
            code = status["health" if url.path == "/healthz" else "app"]
            skip = shed and url.path == "/healthz"
            if slots and code < 500 and not skip:       # a broken backend fails at once
                if slots.acquire(blocking=not shed):
                    time.sleep(0.1)
                    slots.release()
                else:
                    code = 503
        self.send_response(code)
        if code != 204:
            self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 1024

    def handle_error(self, *a):             # Envoy hung up on a request that took too long
        pass


Server(("127.0.0.1", port), Handler).serve_forever()
