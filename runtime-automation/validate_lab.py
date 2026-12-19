#!/usr/bin/env python3
"""Red/green validator for the semantic-routing showroom lab.

Exit 0 + {"state": "green"} when the lab environment is complete:
router deployed, policy loaded, a request routes by content, and the
metrics endpoint counts it. Any failure is state red with a reason.

Run from the terminal tab: python3 runtime-automation/validate_lab.py
"""

import json
import os
import subprocess
import sys
import urllib.request

NAMESPACE = os.environ.get("PROJECT_NAME", "semantic-routing")
ROUTER = f"http://semantic-router.{NAMESPACE}.svc:8080"


def oc(*args):
    result = subprocess.run(["oc", *args], capture_output=True, text=True)
    return result.returncode == 0, (result.stdout or result.stderr).strip()


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        return ok

    ok, out = oc("-n", NAMESPACE, "rollout", "status", "deploy/semantic-router")
    check("router-deployed", ok and "successfully" in out, out[:120])

    ok, out = oc("-n", NAMESPACE, "get", "secret", "semantic-router-backends")
    check("backend-secret", ok, out[:120])

    # routing: nonsense model name must come back with a label header
    try:
        request = urllib.request.Request(
            f"{ROUTER}/v1/chat/completions",
            data=json.dumps({
                "model": "client-sent-name",
                "max_tokens": 8,
                "messages": [{"role": "user", "content": "What is the capital of Portugal?"}],
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            label = response.headers.get("X-Router-Label", "")
            model = response.headers.get("X-Router-Model", "")
            status = response.status
        check("routes-by-content", status == 200 and label == "SIMPLE" and model != "client-sent-name",
              f"label={label} model={model} http={status}")
    except Exception as error:  # noqa: BLE001 - report, never crash
        check("routes-by-content", False, type(error).__name__)

    # metrics: the routed request must be counted
    try:
        with urllib.request.urlopen(f"{ROUTER}/metrics", timeout=5) as response:
            metrics = response.read().decode()
        check(
            "metrics-count-traffic",
            "semantic_router_requests_total" in metrics
            and "semantic_router_tokens_prompt_total 0\n" not in metrics,
            metrics.splitlines()[0] if metrics else "empty",
        )
    except Exception as error:  # noqa: BLE001
        check("metrics-count-traffic", False, type(error).__name__)

    state = "green" if all(c["ok"] for c in checks) else "red"
    print(json.dumps({"state": state, "checks": checks}, indent=2))
    sys.exit(0 if state == "green" else 1)


if __name__ == "__main__":
    main()
