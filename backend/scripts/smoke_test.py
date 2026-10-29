#!/usr/bin/env python3
import sys

import httpx

API_BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/api/v1"

print(f"=== [RecoverySim AI] Running Python Smoke Tests on {API_BASE} ===")

endpoints = [
    ("/health", 200),
    ("/readiness", 200),
]

failed = False
with httpx.Client(timeout=5.0) as client:
    for ep, expected_status in endpoints:
        url = f"{API_BASE}{ep}"
        try:
            resp = client.get(url)
            if resp.status_code == expected_status:
                print(
                    f"  [PASS] GET {ep} -> {resp.status_code} ({resp.json().get('status', 'ok')})"
                )
            else:
                print(f"  [FAIL] GET {ep} -> {resp.status_code} (expected {expected_status})")
                failed = True
        except Exception as exc:
            print(f"  [ERROR] GET {ep} -> {exc}")
            failed = True

if failed:
    print("Smoke tests failed.")
    sys.exit(1)

print("Smoke tests completed successfully.")
