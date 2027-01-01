# gateway-labs

Small labs you can run on your own machine, one for each gateway problem I write about at
[niyazkalathil.dev](https://niyazkalathil.dev). They use the real software. Only the Envoy Gateway lab needs Kubernetes.

| Lab | What it shows |
|---|---|
| [envoy/204-health-check](envoy/204-health-check) | A health check that returns 204 passes the deploy and takes the service down |
| [envoy/panic-mode](envoy/panic-mode) | Envoy sends users to unhealthy backends once fewer than half are healthy: when that helps and when it hurts |
| [envoy-gateway/controller-down](envoy-gateway/controller-down) | Envoy Gateway stops and nobody notices, until the pods change: needs a Kubernetes cluster |

Each folder has its own README with what you need and how to run it.
