# Envoy Gateway is down. Don't deploy.

Stops the Envoy Gateway controller on a real cluster, changes the pods behind it, and measures what users see.

## Set up

You need a test cluster, `kubectl` and Helm. Use one you can break: the scripts stop Envoy Gateway and delete pods.
Tested with Envoy Gateway 1.10.1 on single-node k3s.

```bash
helm install eg oci://docker.io/envoyproxy/gateway-helm --version v1.10.1 \
  -n envoy-gateway-system --create-namespace --wait --timeout 15m
kubectl apply -f lab.yaml
kubectl -n shop wait --for=condition=Programmed gateway/shop --timeout=5m
```

If the cluster already has the Gateway API CRDs (k3s does, for Traefik), install only Envoy Gateway's own first, and
add `--set crds.enabled=false` to the command above:

```bash
helm template eg-crds oci://docker.io/envoyproxy/gateway-crds-helm --version v1.10.1 \
  --set crds.envoyGateway.enabled=true | kubectl apply --server-side -f -
```

## Run it

```bash
./run.sh baseline   # Envoy Gateway is up
./run.sh quiet      # it's down, and nothing changes
./run.sh add        # a fourth pod is added
./run.sh delete     # one of three pods is deleted
./run.sh deploy     # every pod is replaced
./run.sh envoy      # an Envoy proxy restarts
./run.sh recover    # every pod is replaced, then Envoy Gateway comes back
./run.sh reuse      # another service gets checkout's old IPs (slow, starts 70 pods at a time)
```

Turn active health checks on with `kubectl apply -f health-checks.yaml` and run them again.

`reuse` relies on k3s handing out pod IPs in order. It may not find a match on other clusters.

## Results

One run each, at 20 requests a second. The percentages cover the whole run, including the seconds before the change.

| Scenario | Health checks off | Health checks on |
|---|---|---|
| `quiet` | 0% failed | not run |
| `add` | 0% failed, new pod got 0 of 600 requests | the same |
| `delete` | 29% failed, until the end of the run | 6% failed, all within about 10 seconds |
| `deploy` | 86% failed, everything once the old pods were gone | 87% failed, the same |
| `envoy` | 0% failed, the new Envoy never became Ready | not run |
| `reuse` | not measured | 0% failed, but `payments` answered all 600 |

## Clean up

```bash
kubectl delete -f lab.yaml
helm uninstall eg -n envoy-gateway-system
```
