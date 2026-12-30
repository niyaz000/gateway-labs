"""Shows what Envoy's panic mode does to user traffic, with real Envoy and small local backends.

    python3 panic.py wrong-check    # the health check is wrong, the backends are fine
    python3 panic.py broken         # 2 of 3 backends really return 500
    python3 panic.py server-down    # 2 of 3 backends are gone, as when their server dies
    python3 panic.py overload       # like broken, but one backend can't carry all the traffic
    python3 panic.py shed           # like overload, but backends reject extra requests instead of queueing them
    python3 panic.py boundary       # when panic mode starts, including the 72% limit
    python3 panic.py cliff          # 10 backends failing one by one
    python3 panic.py watch          # breaks 2 of 3 and keeps running, for the Prometheus alerts

Needs Python 3 and envoy on your PATH. Uses ports 9101-9107 (up to 9110 for cliff), 9901 and 10000.
"""
import collections
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "envoy.generated.yaml")
RATE = 60       # user requests per second

ENVOY = """
admin:
  address: { socket_address: { address: 127.0.0.1, port_value: 9901 } }
static_resources:
  listeners:
    - name: lab
      address: { socket_address: { address: 127.0.0.1, port_value: 10000 } }
      filter_chains:
        - filters:
            - name: envoy.filters.network.http_connection_manager
              typed_config:
                "@type": type.googleapis.com/envoy.extensions.filters.network.http_connection_manager.v3.HttpConnectionManager
                stat_prefix: lab
                route_config:
                  virtual_hosts:
                    - name: all
                      domains: ["*"]
                      routes:
                        - match: { prefix: "/" }
                          route: { cluster: orders, timeout: 2s }
                http_filters:
                  - name: envoy.filters.http.router
                    typed_config:
                      "@type": type.googleapis.com/envoy.extensions.filters.http.router.v3.Router
  clusters:
    - name: orders
      type: STATIC
      connect_timeout: 1s
      common_lb_config:
%(lb)s
      health_checks:
        - interval: 2s          # short, so the lab doesn't take all day
          no_traffic_interval: 2s   # 60s by default, and Envoy's first check runs before any traffic
          timeout: 1s
          unhealthy_threshold: 2
          healthy_threshold: 2
          http_health_check: { path: /healthz }
      load_assignment:
        cluster_name: orders
        endpoints:
          - lb_endpoints:
%(hosts)s
"""
SETTINGS = {
    "threshold 50 (default)": "        healthy_panic_threshold: { value: 50 }",
    "threshold 0": "        healthy_panic_threshold: { value: 0 }",
    "threshold 30": "        healthy_panic_threshold: { value: 30 }",
    "threshold 100": "        healthy_panic_threshold: { value: 100 }",
    "fail_traffic_on_panic": "        healthy_panic_threshold: { value: 50 }\n"
                             "        zone_aware_lb_config: { fail_traffic_on_panic: true }",
}


def get(url):
    return urllib.request.urlopen(url, timeout=5).read().decode()


def stat(name):
    out = get(f"http://127.0.0.1:9901/stats?filter=^cluster.orders.{name}$").strip()
    return int(out.split(": ")[1]) if out else 0


def user(results):
    try:
        with urllib.request.urlopen("http://127.0.0.1:10000/", timeout=10) as r:
            result = str(r.status)
    except urllib.error.HTTPError as e:
        result = f"{e.code} {e.read().decode()}".strip()
    except Exception as e:
        result = type(e).__name__
    results.append((time.time(), result))


class Lab:
    """Backends, Envoy and a steady stream of users."""

    def __init__(self, setting, count=3, workers=()):
        self.procs, self.results, self.running = [], [], True
        self.ports = [9101 + n for n in range(count)]
        for port in self.ports:
            cmd = [sys.executable, os.path.join(HERE, "backend.py"), str(port)]
            self.procs.append(subprocess.Popen(cmd + list(workers)))
        host = "            - endpoint: { address: { socket_address: { address: 127.0.0.1, port_value: %d } } }"
        with open(CONFIG, "w") as f:
            f.write(ENVOY % {"lb": SETTINGS[setting], "hosts": "\n".join(host % p for p in self.ports)})
        time.sleep(1)
        self.procs.append(subprocess.Popen(["envoy", "-c", CONFIG, "-l", "off", "--concurrency", "1"]))
        time.sleep(2)
        threading.Thread(target=self.traffic, daemon=True).start()
        self.wait_healthy(count)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.running = False
        for p in self.procs:
            p.kill()
            p.wait()

    def traffic(self):
        due = time.time()
        while self.running:                 # users don't slow down because we are slow
            threading.Thread(target=user, args=(self.results,), daemon=True).start()
            due += 1 / RATE
            time.sleep(max(0, due - time.time()))

    def set(self, ports, health, app):
        for port in ports:
            get(f"http://127.0.0.1:{port}/_set?health={health}&app={app}")

    def wait_healthy(self, n):
        end = time.time() + 40
        while stat("membership_healthy") != n:
            if time.time() > end:
                sys.exit(f"gave up waiting for {n} healthy backends")
            time.sleep(0.1)

    def measure(self, seconds):
        time.sleep(1)
        start, panic = time.time(), stat("lb_healthy_panic")
        time.sleep(seconds)
        end, panic = time.time(), stat("lb_healthy_panic") - panic
        time.sleep(3)                       # let slow answers arrive
        return [r for t, r in self.results if start <= t < end], panic


def show(setting, healthy, results, panic):
    ok = sum(r == "200" for r in results)
    detail = ", ".join(f"{n} x {r}" for r, n in collections.Counter(results).most_common())
    print(f"{setting:<25}{healthy:<11}{100 * (1 - ok / len(results)):>5.1f}% failed   "
          f"lb_healthy_panic +{panic:<6}{detail}", flush=True)


def wrong_check():
    for setting in ("threshold 50 (default)", "threshold 0"):
        with Lab(setting) as lab:
            lab.set(lab.ports, health=204, app=200)
            lab.wait_healthy(0)
            show(setting, "0 of 3", *lab.measure(20))


def broken(workers=(), seconds=20, kill=False):
    for setting in ("threshold 50 (default)", "threshold 0", "fail_traffic_on_panic"):
        with Lab(setting, workers=workers) as lab:
            if kill:
                for p in lab.procs[1:3]:
                    p.kill()
            else:
                lab.set(lab.ports[1:], health=503, app=500)
            lab.wait_healthy(1)
            seen, stop = collections.Counter(), time.time() + seconds + 1

            def watch():
                while time.time() < stop:
                    seen[stat("membership_healthy")] += 1
                    time.sleep(0.2)
            threading.Thread(target=watch, daemon=True).start()
            results = lab.measure(seconds)
            show(setting, "/".join(map(str, sorted(seen))) + " of 3", *results)


def boundary():
    for setting, total, healthy in (("threshold 50 (default)", 2, 1), ("threshold 50 (default)", 4, 2),
                                    ("threshold 50 (default)", 5, 2),
                                    ("threshold 30", 3, 1), ("threshold 30", 3, 0),
                                    ("threshold 100", 4, 3), ("threshold 100", 7, 5), ("threshold 100", 3, 2)):
        with Lab(setting, count=total) as lab:
            lab.set(lab.ports[healthy:], health=503, app=500)
            lab.wait_healthy(healthy)
            show(setting, f"{healthy} of {total}", *lab.measure(10))


def cliff():
    for setting in ("threshold 50 (default)", "threshold 30"):
        with Lab(setting, count=10) as lab:
            for healthy in range(10, -1, -1):
                lab.set(lab.ports[healthy:], health=503, app=500)
                lab.wait_healthy(healthy)
                show(setting, f"{healthy} of 10", *lab.measure(5))


def watch():
    with Lab("threshold 50 (default)") as lab:
        print("3 of 3 healthy. Breaking two backends in 60 seconds.", flush=True)
        time.sleep(60)
        lab.set(lab.ports[1:], health=503, app=500)
        lab.wait_healthy(1)
        print(time.strftime("%H:%M:%S"), "1 of 3 healthy. Ctrl-C to stop.", flush=True)
        while True:
            time.sleep(1)


SCENARIOS = {"server-down": lambda: broken(kill=True),
             "wrong-check": wrong_check, "broken": broken, "boundary": boundary, "cliff": cliff, "watch": watch,
             "overload": lambda: broken(workers=("3",), seconds=60),
             "shed": lambda: broken(workers=("3", "shed"), seconds=60)}
if len(sys.argv) != 2 or sys.argv[1] not in SCENARIOS:
    sys.exit(__doc__)
try:
    SCENARIOS[sys.argv[1]]()
except KeyboardInterrupt:
    pass
