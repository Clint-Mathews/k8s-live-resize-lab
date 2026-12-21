"""Run only against the disposable decoded-lab namespace."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

NS = "decoded-lab"
POD = "resize-lab"
WORKERS = ("worker-a", "worker-b")

def k(*args):
    return subprocess.check_output(["kubectl", "-n", NS, *args], text=True)

def state():
    return json.loads(k("get", "pod", POD, "-o", "json"))

def identity(p):
    return {"uid": p["metadata"]["uid"], "containers": {
        c["name"]: [c["containerID"], c["restartCount"]]
        for c in p["status"]["containerStatuses"]}}

def wait_cpu(target, timeout=60):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        p = state()
        current = (p["status"].get("resources") or {}).get("limits", {}).get("cpu")
        pending = [c for c in p["status"].get("conditions", [])
                   if c["type"] in ("PodResizePending", "PodResizeInProgress")
                   and c["status"] == "True"]
        if current == target and not pending:
            return time.monotonic() - started
        if pending:
            print("Resize:", [(c["type"], c.get("reason")) for c in pending], flush=True)
        time.sleep(.5)
    raise RuntimeError("Resize not confirmed; inspect kubectl describe pod.")

def resize(target):
    patch = {"spec": {"resources": {"limits": {"cpu": target}}}}
    k("patch", "pod", POD, "--subresource=resize", "--type=merge",
      "-p", json.dumps(patch))

def measure(label, seconds, out):
    print(f"Measuring {label} for {seconds}s...", flush=True)
    start = time.time()
    time.sleep(seconds)
    end = time.time()
    # Allow final stdout writes; discard partial intervals on either edge.
    time.sleep(2)
    result = {}
    for worker in WORKERS:
        raw = k("logs", POD, "-c", worker)
        (out / f"{label}-{worker}.jsonl").write_text(raw)
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        samples = [r for r in rows if r.get("event") == "sample"
                   and r["end"] - r["seconds"] >= start and r["end"] <= end]
        if len(samples) < max(3, seconds // 2):
            raise RuntimeError(f"Insufficient samples for {worker}; check clock/logs.")
        boots = {r["boot"] for r in samples}
        if len(boots) != 1:
            raise RuntimeError(f"Process restarted in {label}: {worker}")
        result[worker] = {"rate": sum(r["count"] for r in samples) /
                          sum(r["seconds"] for r in samples),
                          "boot": samples[0]["boot"],
                          "first_seq": samples[0]["seq"],
                          "last_seq": samples[-1]["seq"],
                          "samples": len(samples)}
    result["aggregate_rate"] = sum(result[w]["rate"] for w in WORKERS)
    print(json.dumps(result, indent=2), flush=True)
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    if args.seconds < 10:
        ap.error("--seconds must be >= 10")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "version.json").write_text(k("version", "-o", "json"))
    (out / "nodes.json").write_text(k("get", "nodes", "-o", "json"))
    resize("500m")
    wait_cpu("500m")
    time.sleep(3)
    before = state()
    (out / "before.json").write_text(json.dumps(before, indent=2))
    low = measure("500m", args.seconds, out)
    t = time.monotonic()
    print("Patching live Pod: 500m -> 1500m", flush=True)
    resize("1500m")
    wait_cpu("1500m")
    latency = time.monotonic() - t
    time.sleep(3)
    high = measure("1500m", args.seconds, out)
    after = state()
    (out / "after.json").write_text(json.dumps(after, indent=2))
    continuity = identity(before) == identity(after) and all(
        low[w]["boot"] == high[w]["boot"] and low[w]["last_seq"] < high[w]["first_seq"]
        for w in WORKERS)
    summary = {"baseline": low, "resized": high,
               "ratio": high["aggregate_rate"] / low["aggregate_rate"],
               "api_confirmation_seconds": latency,
               "same_pod_and_processes": continuity,
               "identity_before": identity(before), "identity_after": identity(after)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    if not continuity:
        raise SystemExit("Continuity check failed; inspect raw evidence.")

if __name__ == "__main__":
    main()
