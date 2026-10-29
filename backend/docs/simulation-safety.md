# RecoverySim AI — Simulation Safety & Boundary Policies

Disaster recovery and chaos testing carries inherent operational risk. RecoverySim AI enforces strict defensive boundaries by design.

## Core Safety Invariants

1. **Disabled by Default**:
   `SIMULATION_ENABLED=false` is enforced across all default configurations. No scenario can trigger unless an operator explicitly enables this setting.

2. **No Production Targeting**:
   Projects with `environment="production"` cannot be targeted by simulations. Scenarios are restricted to staging, development, or isolated testing clusters.

3. **Allowlist-Only Scenarios**:
   Arbitrary shell commands or user-supplied execution scripts are strictly forbidden. Scenarios must be registered in `ScenarioRegistry`:
   - `service_unavailable`
   - `dependency_timeout`
   - `database_unavailable`
   - `high_latency`
   - `resource_exhaustion`

4. **Sandbox Boundary**:
   Scenarios execute in mock isolated sandbox harnesses that collect telemetry without making mutating network calls to live infrastructure.

5. **Mandatory Human-in-the-Loop for Recovery**:
   Recovery actions (such as restarting services, scaling pods, or failing over replicas) **cannot execute automatically**. An authorized engineer must review and approve the plan before execution.
