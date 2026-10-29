#!/usr/bin/env python3
import os
import sys

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.init_db import init_db
from app.db.repositories.projects import ProjectRepository
from app.db.repositories.runbooks import RunbookRepository
from app.db.repositories.services import ServiceRepository
from app.db.repositories.workspaces import WorkspaceRepository
from app.db.session import SessionLocal
from app.models.project import Project
from app.models.runbook import Runbook
from app.models.service import Service
from app.models.workspace import Workspace


def seed_demo() -> None:
    print("=== Seeding Demo Data for RecoverySim AI ===")
    init_db()  # Ensure tables exist
    with SessionLocal() as db:
        ws_repo = WorkspaceRepository(db)
        prj_repo = ProjectRepository(db)
        svc_repo = ServiceRepository(db)
        rbk_repo = RunbookRepository(db)

        # 1. Workspace
        ws = ws_repo.get_by_slug("default")
        if not ws:
            ws = Workspace(
                name="Demo Workspace",
                slug="default",
                description="Demonstration workspace",
            )
            ws = ws_repo.create(ws)

        # 2. Project
        prj = prj_repo.get_by_slug("core-banking", ws.id)
        if not prj:
            prj = Project(
                workspace_id=ws.id,
                name="Core Banking Platform",
                slug="core-banking",
                environment="staging",
                description="Core payment and transaction processing system",
            )
            prj = prj_repo.create(prj)

        # 3. Services
        svc = svc_repo.get_by_id("svc_payment_api", ws.id)
        if not svc:
            svc = Service(
                id="svc_payment_api",
                workspace_id=ws.id,
                project_id=prj.id,
                name="Payment Processing API",
                service_type="api",
                criticality="tier_1",
                health_endpoint="/health",
            )
            svc_repo.create(svc)

        # 4. Runbook
        rbk = rbk_repo.get_by_id("rbk_db_failover", ws.id)
        if not rbk:
            rbk = Runbook(
                id="rbk_db_failover",
                workspace_id=ws.id,
                title="PostgreSQL Emergency Replica Promotion",
                description="Standard procedure for failing over when primary database is unresponsive",
                steps=[
                    {
                        "step_number": 1,
                        "title": "Check primary health",
                        "action_type": "verification",
                        "command_or_instructions": "Verify primary ping timeout and replica lag < 100ms",
                        "expected_outcome": "Confirm primary down and replica up to date",
                    },
                    {
                        "step_number": 2,
                        "title": "Promote read replica",
                        "action_type": "automated",
                        "command_or_instructions": "Promote replica to read-write primary and update connection string",
                        "expected_outcome": "Replica accepts write traffic",
                    },
                ],
            )
            rbk_repo.create(rbk)

        print("Demo data seeded successfully.")


if __name__ == "__main__":
    seed_demo()
