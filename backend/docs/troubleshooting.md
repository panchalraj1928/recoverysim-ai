# RecoverySim AI — Troubleshooting Guide

### Common Issues & Resolutions

#### 1. Database Connection Error (`psycopg.OperationalError`)
- Ensure PostgreSQL or Supabase is reachable.
- Verify credentials in `backend/.env`.
- For offline local testing without PostgreSQL, use SQLite by setting:
  ```text
  DATABASE_URL=sqlite:///./test.db
  ```

#### 2. Simulation Error (`SimulationSafetyViolationError`)
- By design, simulations are disabled by default.
- Set `SIMULATION_ENABLED=true` in `.env` to run simulations in development/staging.
- Ensure the target project environment is NOT set to `production`.

#### 3. LLM API Key Missing (`LLM_CREDENTIALS_MISSING`)
- Set `OPENAI_API_KEY` or `GEMINI_API_KEY` in `backend/.env`.
- Alternatively, set `LLM_PROVIDER=local` for offline development using the deterministic mock provider.

#### 4. Human Approval Required for Recovery Action
- In accordance with safety policies, recovery actions require an explicit POST request to `/api/v1/recovery/{incident_id}/approve` with `{"approve": true}` before `/execute` can be invoked.
