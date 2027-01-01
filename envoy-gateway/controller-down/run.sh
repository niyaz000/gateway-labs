#!/usr/bin/env bash
# usage: ./run.sh <scenario>
# Turn active health checks on with: kubectl apply -f health-checks.yaml
set -euo pipefail
cd "$(dirname "$0")"
k="kubectl -n shop"
eg="kubectl -n envoy-gateway-system"
url=http://envoy.envoy-gateway-system/hostname

controller() {   # controller 0 | 1
  $eg scale deploy/envoy-gateway --replicas="$1" >/dev/null
  if [ "$1" = 0 ]; then $eg wait --for=delete pod -l control-plane=envoy-gateway --timeout=90s >/dev/null
  else $eg rollout status deploy/envoy-gateway --timeout=120s >/dev/null; fi
}
pods() { $k get pods -l app=checkout -o custom-columns=POD:.metadata.name,IP:.status.podIP,READY:.status.containerStatuses[0].ready --no-headers; }
traffic() { $k exec client -- python3 /tmp/client.py $url "$@"; }
reset() {        # controller up, three pods, every Envoy up to date
  controller 1
  $k scale deploy/checkout --replicas=3 >/dev/null
  $k rollout status deploy/checkout --timeout=120s >/dev/null
  $eg rollout status deploy/envoy --timeout=180s >/dev/null
  sleep 30
}

$k cp client.py client:/tmp/client.py
echo "== $1 (health checks: $($k get backendtrafficpolicy -o name | grep -q . && echo on || echo off))"
reset
echo "before:"; pods

case "$1" in
  baseline) traffic 20 ;;
  quiet)    controller 0; traffic 30 ;;
  add)      controller 0; $k scale deploy/checkout --replicas=4; $k rollout status deploy/checkout; sleep 15; pods; traffic 30 ;;
  delete)   controller 0; (sleep 5; $k delete pod "$(pods | head -1 | awk '{print $1}')" --wait=false) & traffic 60; wait; pods ;;
  deploy)   controller 0; (sleep 5; $k rollout restart deploy/checkout) & traffic 90; wait; pods ;;
  recover)  controller 0; $k rollout restart deploy/checkout; $k rollout status deploy/checkout; sleep 25
            (sleep 10; $eg scale deploy/envoy-gateway --replicas=1; date +%T; $eg rollout status deploy/envoy-gateway; date +%T) & traffic 60; wait ;;
  envoy)    # a proxy restarts while the controller is down
            controller 0; old=$($eg get pods -l app.kubernetes.io/name=envoy -o name | head -1)
            $eg delete "$old" --wait=false; traffic 90
            $eg get pods -l app.kubernetes.io/name=envoy
            controller 1; $eg rollout status deploy/envoy --timeout=120s; $eg get pods -l app.kubernetes.io/name=envoy ;;
  reuse)    # old checkout IPs are given to another service's pods
            old=$(pods | awk '{print $2}'); controller 0
            $k rollout restart deploy/checkout; $k rollout status deploy/checkout >/dev/null; sleep 25
            $k create deploy payments --image=registry.k8s.io/e2e-test-images/agnhost:2.53 --replicas=70 -- /agnhost netexec --http-port=8080
            # k3s hands out pod IPs in order, so replace the pods until it comes round to the old ones
            for i in 1 2 3 4 5 6 7 8; do
              $k rollout status deploy/payments --timeout=300s >/dev/null
              ips=$($k get pods -l app=payments --field-selector=status.phase=Running -o jsonpath='{range .items[*]}{.status.podIP}{"\n"}{end}')
              hit=$(comm -12 <(sort <<<"$old") <(sort <<<"$ips")); [ -n "$hit" ] && break
              $k scale deploy/payments --replicas=0 >/dev/null; $k wait --for=delete pod -l app=payments --timeout=120s >/dev/null
              $k scale deploy/payments --replicas=70 >/dev/null
            done
            echo "old checkout IPs now used by payments:" $hit; sleep 15; traffic 30
            $k delete deploy payments ;;
  *) echo "unknown scenario: $1"; exit 1 ;;
esac
