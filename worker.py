import hashlib
import json
import os
import time
import uuid

def main():
    boot = uuid.uuid4().hex[:12]
    seq = total = 0
    print(json.dumps({"event": "boot", "worker": os.getenv("WORKER", "local"),
                      "boot": boot, "pid": os.getpid()}), flush=True)
    while True:
        start = time.monotonic()
        count = 0
        while time.monotonic() - start < 1:
            hashlib.pbkdf2_hmac("sha256", b"decoded", b"demo", 10000)
            count += 1
        elapsed = time.monotonic() - start
        total += count
        seq += 1
        print(json.dumps({"event": "sample", "worker": os.getenv("WORKER", "local"),
                          "boot": boot, "seq": seq, "total": total,
                          "count": count, "seconds": elapsed,
                          "end": time.time(), "rate": count / elapsed}), flush=True)

if __name__ == "__main__":
    main()
