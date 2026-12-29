"""Rolls three local backends from 200 to 204 behind Envoy and prints what users get.

    python3 rollout.py            # default Envoy behaviour: ends in an outage
    python3 rollout.py --fix      # expected_statuses accepts any 2xx
    python3 rollout.py --pause 45 # seconds between backends (default 15)

Needs Python 3 and envoy on your PATH. Uses ports 9101-9103, 9201-9203, 9901 and 10000.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EDS = os.path.join(HERE, "endpoints.json")
CONFIG = os.path.join(HERE, "envoy.generated.yaml")

args = argparse.ArgumentParser()
args.add_argument("--fix", action="store_true")
args.add_argument("--pause", type=float, default=15)
args = args.parse_args()

ENVOY = """
node: { id: lab, cluster: lab }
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
                          route: { cluster: backend }
                http_filters:
                  - name: envoy.filters.http.router
                    typed_config:
                      "@type": type.googleapis.com/envoy.extensions.filters.http.router.v3.Router
  clusters:
    - name: backend
      type: EDS
      eds_cluster_config:
        eds_config:
          path_config_source: { path: "%s" }
      connect_timeout: 1s
      ignore_health_on_host_removal: true       # drop removed backends at once
      common_lb_config:
        healthy_panic_threshold: { value: 0 }   # never send users to an unhealthy backend
      health_checks:
        - interval: 10s
          timeout: 3s
          unhealthy_threshold: 3
          healthy_threshold: 2
          http_health_check:
            path: /healthz
""" % EDS
if args.fix:
    ENVOY += "            expected_statuses:\n              - { start: 200, end: 300 }\n"


def get(url):
    return urllib.request.urlopen(url, timeout=2).read().decode()


def stat(name):
    out = get(f"http://127.0.0.1:9901/stats?filter=^cluster.backend.{name}$").strip()
    return out.split(": ")[1] if out else "?"


def users():
    try:
        return str(urllib.request.urlopen("http://127.0.0.1:10000/", timeout=5).status)
    except urllib.error.HTTPError as e:
        return f"{e.code} {e.read().decode()}"


def start_backend(port, code):
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "backend.py"), str(port), str(code)])
    time.sleep(1)
    return p


def publish(ports):
    hosts = [{"endpoint": {"address": {"socket_address": {"address": "127.0.0.1", "port_value": p}}}} for p in ports]
    body = {"version_info": str(time.time()), "resources": [{
        "@type": "type.googleapis.com/envoy.config.endpoint.v3.ClusterLoadAssignment",
        "cluster_name": "backend", "endpoints": [{"lb_endpoints": hosts}]}]}
    with open(EDS + ".tmp", "w") as f:
        json.dump(body, f)
    os.rename(EDS + ".tmp", EDS)        # Envoy reloads when the file is replaced


def report(step):
    print(f"{step:<24}{stat('membership_healthy') + ' of 3':<18}{stat('health_check.failure'):<16}"
          f"{stat('health_check.network_failure'):<18}{users()}", flush=True)


backends, envoy = {}, None
try:
    for port in range(9101, 9104):
        backends[port] = start_backend(port, 200)
    publish(backends)
    with open(CONFIG, "w") as f:
        f.write(ENVOY)
    envoy = subprocess.Popen(["envoy", "-c", CONFIG, "-l", "error"])
    time.sleep(4)
    print(f"{'':<24}{'healthy':<18}{'check failures':<16}{'network failures':<18}users get")
    report("all backends on 200")
    for n in range(3):
        backends[9201 + n] = start_backend(9201 + n, 204)
        old = backends.pop(9101 + n)
        publish(backends)
        old.kill()
        time.sleep(args.pause)
        report(f"backend {n + 1} now on 204")
    if sys.stdin.isatty():
        input("\nEnvoy is still running: try http://localhost:9901/clusters. Press Enter to stop. ")
except KeyboardInterrupt:
    pass
finally:
    for p in [envoy, *backends.values()]:
        if p:
            p.kill()
