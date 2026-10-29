#!/usr/bin/env python3
import sys

print("=== [RecoverySim AI] Checking Backend Environment ===")
major, minor, micro = sys.version_info[:3]
print(f"Python Version: {major}.{minor}.{micro}")

if (major, minor) != (3, 12):
    print(f"Error: Python 3.12 is required. Detected: {major}.{minor}")
    sys.exit(1)

required_packages = [
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic_settings",
    "sqlalchemy",
    "alembic",
    "httpx",
    "jwt",
]

missing = []
for pkg in required_packages:
    try:
        __import__(pkg)
        print(f"  [OK] {pkg}")
    except ImportError:
        print(f"  [MISSING] {pkg}")
        missing.append(pkg)

if missing:
    print(f"\nMissing required packages: {missing}")
    sys.exit(1)

print("\nEnvironment check passed successfully!")
