# Decoded by Clint: live Pod CPU resize lab

Kubernetes 1.38 graduated pod-level resources and in-place pod-level resize to
stable. Run on a disposable Linux Kubernetes 1.38 cluster. Runtime support
matters: the official docs recommend containerd >=2.3 or CRI-O >=1.33.

## What one trial does

```mermaid
flowchart TD
    A["Set shared Pod CPU limit to 500m and wait for applied status"]
    B["Warm up, then measure both workers for 20 seconds"]
    C["Patch the same Pod: 500m → 1500m"]
    D["Wait for Kubernetes to report the new limit as applied"]
    E["Warm up, then measure both workers for 20 seconds again"]
    F["Compare combined throughput and check that the same Pod and workers stayed running"]
    A --> B --> C --> D --> E --> F
```

Both workers run concurrently and share one Pod-level CPU limit. The CPU
request stays at `250m`. The continuity check compares the Pod UID, container
IDs, restart counts, and each worker's boot ID and sample sequence.

## Quick start (macOS, Docker Desktop, Minikube, kubectl, Python 3)
### Create a Kubernetes 1.38 cluster with Minikube

If Minikube is missing, install it with `brew install minikube`. Open Docker
Desktop and wait for the engine to start. Give its Linux VM at least 2 CPU
cores and 3–4 GiB of memory.

Minikube uses Docker Desktop to host a single Linux node and downloads the
published Kubernetes binaries and images. No local build is required.

```sh
docker info --format '{{.ServerVersion}}' &&
minikube start -p decoded-138 --keep-context --driver=docker \
  --container-runtime=containerd --kubernetes-version=v1.38.0
```

The `-p decoded-138` flag names the Minikube profile and creates a matching
`decoded-138` context in kubeconfig on startup. `--keep-context` leaves your
current context selected. If Docker does not respond to `docker info`, restart
Docker Desktop before retrying. If kubectl says the context does not exist,
check `minikube status -p decoded-138` and make sure `minikube start` succeeded.

Wait for the node to be ready, then verify the server version and runtime:

```sh
kubectl --context decoded-138 wait --for=condition=Ready node/decoded-138 --timeout=75s
kubectl --context decoded-138 version
kubectl --context decoded-138 get nodes -o wide
```

Look for `Server Version: v1.38.0` and a `Ready` node. The
`--container-runtime=containerd` flag selects containerd but does not pin its
version. The tested Minikube v1.38.1 setup reported `containerd://2.2.1`, below
the recommended 2.3 minimum for this lab. Check the runtime before benchmarking;
a `Ready` node alone does not verify pod-level resize support.

### Deploy and run sequentially

From the lab directory, after confirming the Kubernetes and runtime versions,
select the new context explicitly: `bench.py` uses the current context.

```sh
kubectl config use-context decoded-138
kubectl create namespace decoded-lab
kubectl auth can-i patch pods/resize -n decoded-lab  # Expect yes.
kubectl -n decoded-lab create configmap worker-code --from-file=worker.py
kubectl apply -f pod.yaml
kubectl -n decoded-lab wait --for=condition=Ready pod/resize-lab --timeout=180s
```

Run one trial at a time: both workers run together inside each trial, but
parallel trials would change the CPU limit on the same Pod at the same time.
Use fresh output directories; the script refuses to overwrite existing ones.

```sh
python3 bench.py --out trial1 &&
python3 bench.py --out trial2 &&
python3 bench.py --out trial3
```
Use a matching kubectl client (within supported version skew).
The script changes the CPU limit only; request remains 250m. Each trial
resets to 500m, warms up, measures 20 s, raises limit to 1500m, waits for actual
status, warms up and measures another 20 s. Raw logs and before/after Pod state
are saved. Rate is PBKDF2 calls/s, not HTTP throughput. Compare median trial ratios.
Process identity uses boot token, monotonic sequence and container identity.

Inspect before and after:
```sh
kubectl -n decoded-lab get pod resize-lab -o yaml
kubectl -n decoded-lab logs -f resize-lab -c worker-a
kubectl -n decoded-lab describe pod resize-lab
minikube -p decoded-138 ssh -- 'sudo find /sys/fs/cgroup -name cpu.max | grep pod'
```
Match the Pod UID, replacing hyphens with underscores for systemd paths.
Read the **parent Pod** cpu.max and cpu.stat at both limits, not only a child.
For cgroup v1, inspect cpu.cfs_quota_us and cpu.cfs_period_us instead.
No metrics-server is required. Inspect node runtime in nodes.json.
API confirmation timing is polling-limited, not exact kernel actuation time.
No zero-downtime claim: there is no network request workload here.

### Stop or clean up the Minikube cluster

Stop the cluster to keep it for later, or delete the profile to remove the
cluster and its workloads:

```sh
minikube stop -p decoded-138
# Or, when finished with the lab:
minikube delete -p decoded-138
```

## Saved experiment results

[`trial1/`](trial1/), [`trial2/`](trial2/), and [`trial3/`](trial3/) contain
Batch B from the article, recorded on Kubernetes v1.38.0 with containerd 2.2.1.
The saved summaries, worker logs, Pod snapshots, and version and node metadata
support those three trials. Batch A and the separate kernel quota and
throttling captures are not included.

## Sources
- https://kubernetes.io/blog/2026/12/16/kubernetes-v1-38-release/
- https://kubernetes.io/docs/tasks/configure-pod-container/resize-pod-resources/
- https://www.kubernetes.dev/resources/keps/5419/
- https://github.com/kubernetes/enhancements/blob/master/keps/sig-node/2837-pod-level-resource-spec/README.md
- https://docs.kernel.org/admin-guide/cgroup-v2.html
