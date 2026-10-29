# RecoverySim AI — Security Architecture

## Multi-Tenancy Isolation
Every persistent domain entity (`User`, `Project`, `Document`, `DocumentChunk`, `Simulation`, `Incident`, `AuditLog`) is strictly scoped to a `workspace_id`.
All repository operations filter queries with `WHERE workspace_id = :ws_id`. Cross-workspace data leakage is strictly prohibited.

## Authentication & Session Security
- Passwords are encrypted with salted PBKDF2-HMAC-SHA256 (100,000 iterations).
- JWT tokens are signed using HMAC-SHA256 with short-lived expiration.
- Tokens include user ID, workspace ID, and role claims.

## Threat Model & Mitigations
- **Prompt Injection**: Handled by regex sanitization and strict delimiter separation in `RAGGuardrails`.
- **Arbitrary Command Execution**: Disallowed by design. All simulations use deterministic mock harnesses.
- **Uncontrolled Recovery Actions**: Gated by mandatory human approval (`ApprovalWorkflow.assert_authorized`).
- **Secret Leakage**: Environment secrets are masked from exceptions and logs. Stack traces are masked in 500 error responses.
