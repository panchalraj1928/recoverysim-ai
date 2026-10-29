# RecoverySim AI — API Reference

All application endpoints are versioned under `/api/v1/`. Interactive documentation is served via OpenAPI at `/docs`.

## Endpoint Summary

| Method | Endpoint | Description | Role Required |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health` | Liveness health probe | Public |
| `GET` | `/api/v1/readiness` | Readiness database probe | Public |
| `POST` | `/api/v1/auth/login` | Authenticate & obtain JWT | Public |
| `POST` | `/api/v1/auth/register` | Register user & workspace | Public |
| `GET` | `/api/v1/users/me` | Current user profile | Authenticated |
| `GET` | `/api/v1/workspaces/current` | Active workspace details | Authenticated |
| `GET` | `/api/v1/projects/` | List workspace projects | Authenticated |
| `POST` | `/api/v1/projects/` | Create project | Engineer |
| `GET` | `/api/v1/services/` | List monitored services | Authenticated |
| `POST` | `/api/v1/documents/upload` | Upload & index operational doc | Engineer |
| `POST` | `/api/v1/knowledge/query` | RAG search with citations | Authenticated |
| `POST` | `/api/v1/chat/` | Incident assistance chat | Authenticated |
| `GET` | `/api/v1/simulations/scenarios` | List allowed simulation scenarios | Authenticated |
| `POST` | `/api/v1/simulations/trigger` | Trigger controlled simulation | Engineer |
| `POST` | `/api/v1/recovery/{id}/plan` | Generate recovery plan | Engineer |
| `POST` | `/api/v1/recovery/{id}/approve` | Human authorization gate | Engineer |
| `POST` | `/api/v1/recovery/{id}/execute` | Execute recovery actions (dry-run) | Engineer |
| `GET` | `/api/v1/evaluations/` | List reliability evaluations | Authenticated |
| `GET` | `/api/v1/audit-logs/` | Immutable audit trail | Engineer |
| `GET` | `/api/v1/admin/system-info` | Platform diagnostic overview | Admin |
