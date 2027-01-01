"""Sends a steady stream of requests and reports what users would see.

usage: python3 client.py URL [seconds] [requests per second]

Each request gets its own thread and connection, so slow ones don't hold up the rest.
"""
import collections, http.client, sys, threading, time, urllib.parse

url = urllib.parse.urlsplit(sys.argv[1])
seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 30
rate = int(sys.argv[3]) if len(sys.argv) > 3 else 20
results, lock = [], threading.Lock()


def send(offset):
    start = time.monotonic()
    try:
        c = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=60)
        c.request("GET", url.path or "/")
        r = c.getresponse()
        body = r.read().decode(errors="replace").strip()
        status, who = str(r.status), body if r.status == 200 else body[:90]
        c.close()
    except Exception as e:
        status, who = "error", type(e).__name__
    with lock:
        results.append((offset, status, who, time.monotonic() - start))


begin, threads = time.monotonic(), []
for i in range(seconds * rate):
    time.sleep(max(0, begin + i / rate - time.monotonic()))
    t = threading.Thread(target=send, args=(i / rate,))
    t.start()
    threads.append(t)
for t in threads:
    t.join()

total = len(results)
failed = [r for r in results if r[1] != "200"]
times = sorted(r[3] for r in results)
slow = sum(t > 1 for t in times)
print(f"{total} requests, {len(failed)} failed ({len(failed) / total:.0%}), {slow} took over 1s ({slow / total:.0%})")
print(f"time: median {times[total // 2]:.3f}s, p95 {times[int(total * .95)]:.3f}s, max {times[-1]:.3f}s")
if failed:
    print(f"failures sent between {min(r[0] for r in failed):.1f}s and {max(r[0] for r in failed):.1f}s")
for (status, who), n in collections.Counter((r[1], r[2]) for r in results).most_common():
    print(f"{n:6}  {status}  {who}")
