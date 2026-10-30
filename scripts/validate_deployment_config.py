#!/usr/bin/env python3
"""
Validates RecoverySim AI production deployment configurations, environment variable
documentation, and repository secret safety for CI/CD:
- Frontend on Vercel (vercel.json + .vercelignore, Next.js only)
- Backend on Render (render.yaml + backend/.python-version, FastAPI ASGI)
- No tracked .env files or leaked credentials in git-tracked files
- All production environment variable names documented in .env.example / backend/.env.example
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FRONTEND_ENV_VARS = [
    "NEXT_PUBLIC_APP_URL",
    "NEXT_PUBLIC_API_URL",
    "NEXT_PUBLIC_SUPABASE_URL",
    "NEXT_PUBLIC_SUPABASE_ANON_KEY",
]

REQUIRED_BACKEND_ENV_VARS = [
    "ENVIRONMENT",
    "DEBUG",
    "AUTH_PROVIDER",
    "ALLOW_AUTO_ACCOUNT_LINKING",
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_JWT_SECRET",
    "JWT_SECRET_KEY",
    "DATABASE_URL",
    "CORS_ORIGINS",
    "CORS_ORIGIN_REGEX",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "EMBEDDING_PROVIDER",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIMENSIONS",
    "GEMINI_API_KEY",
    "REDIS_URL",
    "SIMULATION_ENABLED",
    "ALLOW_EXTERNAL_MUTATIONS",
]

FORBIDDEN_NEXT_PUBLIC_SECRETS = [
    "NEXT_PUBLIC_SUPABASE_SERVICE_ROLE_KEY",
    "NEXT_PUBLIC_SUPABASE_JWT_SECRET",
    "NEXT_PUBLIC_JWT_SECRET_KEY",
    "NEXT_PUBLIC_DATABASE_URL",
    "NEXT_PUBLIC_GEMINI_API_KEY",
    "NEXT_PUBLIC_OPENAI_API_KEY",
]

SECRET_PATTERNS = [
    ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Supabase Secret Key", re.compile(r"\bsb_secret_[A-Za-z0-9_-]{16,}\b")),
    ("OpenAI Project Key", re.compile(r"\bsk-proj-[A-Za-z0-9_-]{20,}\b")),
    ("Google Gemini Live Key", re.compile(r"\bAIzaSy[A-Za-z0-9_-]{33}\b")),
]


def fail(message: str) -> None:
    print(f"[FAIL] {message}", file=sys.stderr)
    sys.exit(1)


def check_tracked_files_and_secrets() -> None:
    try:
        out = subprocess.check_output(
            ["git", "ls-files"], cwd=REPO_ROOT, text=True, stderr=subprocess.DEVNULL
        )
        tracked_files = [line.strip() for line in out.splitlines() if line.strip()]
    except Exception:
        tracked_files = []

    for rel_path in tracked_files:
        name = Path(rel_path).name
        if (name == ".env" or name.startswith(".env.")) and not name.endswith(".example"):
            fail(f"Forbidden environment file is tracked in git: {rel_path}")

        full_path = REPO_ROOT / rel_path
        if not full_path.is_file():
            continue
        try:
            content = full_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        for label, pattern in SECRET_PATTERNS:
            if pattern.search(content):
                fail(f"Potential {label} detected in tracked file: {rel_path}")


def check_vercel_frontend_config() -> None:
    vercel_json_path = REPO_ROOT / "vercel.json"
    if not vercel_json_path.is_file():
        fail("Missing root vercel.json")

    config = json.loads(vercel_json_path.read_text(encoding="utf-8"))
    if config.get("framework") != "nextjs":
        fail("vercel.json must set 'framework' to 'nextjs'")

    if "services" in config:
        fail("vercel.json must not define multi-service backend hosting; backend runs on Render")

    git_cfg = config.get("git", {})
    deploy_enabled = git_cfg.get("deploymentEnabled", {})
    if deploy_enabled.get("main") is not False:
        fail("vercel.json must set git.deploymentEnabled.main=false so CI gates production deploys")

    if (REPO_ROOT / "api" / "index.py").exists():
        fail("api/index.py must not exist in root; backend must not be deployed on Vercel")

    if (REPO_ROOT / "requirements.txt").exists():
        fail("Root requirements.txt must not exist; backend dependencies belong in backend/requirements.txt")

    vercelignore_path = REPO_ROOT / ".vercelignore"
    if not vercelignore_path.is_file():
        fail("Missing .vercelignore")
    vercelignore_text = vercelignore_path.read_text(encoding="utf-8")
    if "backend/" not in vercelignore_text:
        fail(".vercelignore must exclude 'backend/' so backend source is not deployed to Vercel")


def check_render_backend_config() -> None:
    render_yaml_path = REPO_ROOT / "render.yaml"
    if not render_yaml_path.is_file():
        fail("Missing root render.yaml")

    render_text = render_yaml_path.read_text(encoding="utf-8")
    required_snippets = [
        "type: web",
        "name: recoverysim-backend",
        "runtime: python",
        "rootDir: backend",
        "autoDeploy: false",
        "buildCommand: pip install --upgrade pip && pip install -r requirements.txt",
        "startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT",
        "healthCheckPath: /api/v1/health",
    ]
    for snippet in required_snippets:
        if snippet not in render_text:
            fail(f"render.yaml missing required configuration: '{snippet}'")

    py_version_path = REPO_ROOT / "backend" / ".python-version"
    if not py_version_path.is_file():
        fail("Missing backend/.python-version")
    if not py_version_path.read_text(encoding="utf-8").strip().startswith("3.12"):
        fail("backend/.python-version must specify Python 3.12.x")


def check_env_documentation() -> None:
    frontend_env = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    backend_env = (REPO_ROOT / "backend" / ".env.example").read_text(encoding="utf-8")

    for var in REQUIRED_FRONTEND_ENV_VARS:
        if f"{var}=" not in frontend_env:
            fail(f"Frontend variable '{var}' is not documented in .env.example")

    for var in REQUIRED_BACKEND_ENV_VARS:
        if f"{var}=" not in backend_env:
            fail(f"Backend variable '{var}' is not documented in backend/.env.example")

    combined = frontend_env + "\n" + backend_env
    for forbidden in FORBIDDEN_NEXT_PUBLIC_SECRETS:
        if forbidden in combined:
            fail(f"Server-side secret must never use NEXT_PUBLIC_ prefix: {forbidden}")


def check_github_actions_workflows() -> None:
    ci_cd_path = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    if not ci_cd_path.is_file():
        fail("Missing .github/workflows/ci-cd.yml")

    workflow_text = ci_cd_path.read_text(encoding="utf-8")
    required_workflow_markers = [
        "config-and-security-audit:",
        "frontend-ci:",
        "backend-ci:",
        "deploy-preview-frontend:",
        "deploy-production-backend:",
        "deploy-production-frontend:",
        "npm ci",
        "npm run lint",
        "npx tsc --noEmit",
        "npm run build",
        "ruff check .",
        "mypy app",
        "pytest -v",
        "if: github.event_name == 'push' && github.ref == 'refs/heads/main'",
    ]
    for marker in required_workflow_markers:
        if marker not in workflow_text:
            fail(f".github/workflows/ci-cd.yml missing required marker: '{marker}'")


def main() -> None:
    check_tracked_files_and_secrets()
    check_vercel_frontend_config()
    check_render_backend_config()
    check_env_documentation()
    check_github_actions_workflows()
    print("[PASS] Deployment configuration, CI/CD workflow, env documentation, and secret checks succeeded.")


if __name__ == "__main__":
    main()
