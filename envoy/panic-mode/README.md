# Envoy's panic mode ignores your health checks

Shows what Envoy's panic mode does to user traffic, using real Envoy and small local backends. When fewer than half
of the backends are healthy, Envoy ignores its health checks and sends users to all of them.

## Run it

You need Python 3 and [Envoy](https://www.envoyproxy.io/docs/envoy/latest/start/install) on your PATH.
Tested with Envoy 1.39 on macOS.

```bash
python3 panic.py wrong-check    # the health check is wrong, the backends are fine
python3 panic.py broken         # 2 of 3 backends really return 500
python3 panic.py server-down    # 2 of 3 backends are gone
python3 panic.py overload       # like broken, but one backend can't carry all the traffic
python3 panic.py shed           # like overload, but backends reject extra requests instead of queueing them
python3 panic.py boundary       # when panic mode starts
python3 panic.py cliff          # 10 backends failing one by one
```

Each one sends 60 requests a second and prints the share that failed. Keep the computer awake while it runs: if it
sleeps, the delayed requests all go out at once and the numbers are wrong.

## Results

| Scenario | Healthy | Threshold 50 (default) | Threshold 0 | `fail_traffic_on_panic` |
|---|---|---|---|---|
| `wrong-check` | 0 of 3 | 0% | 100% | not run |
| `broken` | 1 of 3 | 67% | 0% | 100% |
| `server-down` | 1 of 3 | 67% | 0% | 100% |
| `overload` | 1 of 3 | 67% | 88% | 100% |
| `shed` | 1 of 3 | 67% | 57% | 100% |

In `overload`, each backend handles about 30 requests a second, and health checks wait in the same queue as users.
With a threshold of 0, the last healthy backend fails its health checks too, and Envoy has nobody left to use.

`boundary` shows when panic mode starts:

| Threshold | Healthy | Panic mode |
|---|---|---|
| 50 | 1 of 2 | No, 50% isn't below 50 |
| 50 | 2 of 4 | No |
| 50 | 2 of 5 | Yes |
| 30 | 1 of 3 | No |
| 30 | 0 of 3 | Yes |
| 100 | 3 of 4 | No |
| 100 | 5 of 7 | No |
| 100 | 2 of 3 | Yes |

The rows with 100 look odd because Envoy multiplies the healthy share by 1.4, its default
[overprovisioning factor](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/priority),
and ignores the threshold when the result reaches 100%. So with one priority level, panic mode can't start at about
72% healthy or more, however high the threshold is.

`cliff` takes 10 backends down one by one. Panic mode starts all at once:

| Backends down | Threshold 50 | Threshold 30 |
|---|---|---|
| 0 to 5 | 0% | 0% |
| 6 | 60% | 0% |
| 7 | 70% | 0% |
| 8 | 80% | 80% |
| 9 | 90% | 90% |
| 10 | 100% | 100% |

## What users see when a backend is dead

`errors.yaml` has one cluster for each way a backend can be dead, and logs Envoy's response flags. Run each line in
its own terminal, then wait a few seconds before the `curl`s so that the health checks fail first:

```bash
nc -lk 9556              # accepts connections and never answers
envoy -c errors.yaml -l off
for p in refused no-answer hang panic-off fail-on-panic; do curl -w " %{http_code} %{time_total}s\n" localhost:10000/$p; done
```

| Path | The backend | Users see | After | Flag |
|---|---|---|---|---|
| `/refused` | Its process is gone | 503 | A few ms | `UF` |
| `/no-answer` | Its node is gone | 503 | 5s, the default `connect_timeout` | `UF` |
| `/hang` | It accepts connections but never answers | 504 | 15s, the default route timeout | `UT` |
| `/panic-off` | Dead, with a threshold of 0 | 503 | At once | `UH` |
| `/fail-on-panic` | Dead, with `fail_traffic_on_panic` | 503 | At once | `UH` |

## See the alerts fire

Run [Prometheus](https://prometheus.io/download/) in a second terminal, from this folder:

```bash
python3 panic.py watch
prometheus --config.file=prometheus.yml
```

Two backends break after a minute. At http://localhost:9090/alerts, `EnvoyPanicMode` fires about a minute after that,
and `EnvoyUnhealthyBackends` after about five.

## Files

| File | What it is |
|---|---|
| `panic.py` | Starts everything, sends the traffic and prints the results. The Envoy config is in here |
| `backend.py` | One backend. Its statuses can be changed while it runs, and its capacity can be limited |
| `errors.yaml` | Envoy config for the dead backend test |
| `rules.yml` | The Prometheus alerts |
| `prometheus.yml` | Scrapes Envoy and loads the alerts |
