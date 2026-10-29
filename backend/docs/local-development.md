# RecoverySim AI — Local Development Guide (macOS)

## Quick Start Commands

```bash
# 1. Enter backend directory
cd backend

# 2. Activate Python 3.12 virtual environment
source .venv/bin/activate

# 3. Configure environment
cp .env.example .env

# 4. Start backend server with auto-reload
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Running Verification Commands

```bash
# Run pytest test suite
pytest

# Run linter
ruff check .

# Run static type checker
mypy app

# Seed demo data
python scripts/seed_demo_data.py
```
