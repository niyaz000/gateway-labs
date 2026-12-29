# Envoy thinks 204 is unhealthy

Replays a rolling deploy where `/healthz` changes from 200 to 204, using real Envoy and three small local backends.
Every new backend returns 204, Envoy accepts only 200 by default, and the deploy ends in an outage.

## Run it

You need Python 3 and [Envoy](https://www.envoyproxy.io/docs/envoy/latest/start/install) on your PATH.
Tested with Envoy 1.39 on macOS.

```bash
python3 rollout.py          # the outage
python3 rollout.py --fix    # the same deploy with expected_statuses set
```

The outage looks like this:

```
                        healthy           check failures  network failures  users get
all backends on 200     3 of 3            0               0                 200
backend 1 now on 204    2 of 3            2               0                 200
backend 2 now on 204    1 of 3            6               0                 200
backend 3 now on 204    0 of 3            11              0                 503 no healthy upstream
```

With `--fix`, all three stay healthy and users always get a 200.

## See the alert fire before the outage

Slow the rollout down, and run [Prometheus](https://prometheus.io/download/) in a second terminal, from this folder:

```bash
python3 rollout.py --pause 45
prometheus --config.file=prometheus.yml
```

Then open http://localhost:9090/alerts. In my run the alert fired with one old backend left, about 20 seconds before
users started getting 503s.

## Files

| File | What it is |
|---|---|
| `rollout.py` | Starts everything and replaces the backends one by one. The Envoy config is in here |
| `backend.py` | One backend: `/healthz` returns the status code you give it |
| `rules.yml` | The Prometheus alert |
| `prometheus.yml` | Scrapes Envoy and loads the alert |
