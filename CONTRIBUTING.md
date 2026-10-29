# Contributing to RecoverySim AI

Thank you for your interest in contributing to RecoverySim AI!

## Code of Conduct
We are committed to providing a welcoming, inclusive, and harassment-free environment for everyone.

## Development Workflow

1. Fork or branch from `main`.
2. Ensure your local environment meets requirements:
   - Node.js 20+
   - Python 3.12 (use the `backend/.venv` environment)
3. Backend checks must pass before opening a PR:
   ```bash
   cd backend
   ruff check .
   ruff format --check .
   mypy app
   pytest
   ```
4. Frontend checks:
   ```bash
   npm run lint
   npm run build
   ```
5. Follow git commit conventions (Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`).
6. Ensure any new API endpoint or data model includes comprehensive tests and documentation.
