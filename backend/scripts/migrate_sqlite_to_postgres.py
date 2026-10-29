#!/usr/bin/env python3
"""
RecoverySim AI — Non-Destructive SQLite-to-PostgreSQL Data Transfer Utility.

PURPOSE:
Safely copies local SQLite rows (workspaces, users, projects, services, documents,
document_chunks with 1536-dim embeddings, runbooks, simulations, incidents,
evaluations, and audit_logs) into the target PostgreSQL database without deleting
or overwriting any existing PostgreSQL records.

DEFAULTS TO --dry-run MODE. Pass --execute explicitly after approval to write rows.

USAGE:
    # Dry-run inspection (no writes to PostgreSQL):
    python backend/scripts/migrate_sqlite_to_postgres.py --sqlite-url sqlite:///./backend/recoverysim_dev.db

    # Execute non-destructive insert of missing rows:
    python backend/scripts/migrate_sqlite_to_postgres.py --sqlite-url sqlite:///./backend/recoverysim_dev.db --execute
"""

import argparse
import os
import sys
from typing import Any

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import normalize_database_url
from app.core.security import EXTERNAL_AUTH_DISABLED_PASSWORD
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.evaluation import Evaluation
from app.models.incident import Incident
from app.models.project import Project
from app.models.runbook import Runbook
from app.models.service import Service
from app.models.simulation import Simulation
from app.models.user import User
from app.models.workspace import Workspace

# Ordered by foreign-key dependency graph
ORDERED_MODELS: list[tuple[str, type[Any]]] = [
    ("workspaces", Workspace),
    ("users", User),
    ("projects", Project),
    ("services", Service),
    ("documents", Document),
    ("document_chunks", DocumentChunk),
    ("runbooks", Runbook),
    ("simulations", Simulation),
    ("incidents", Incident),
    ("evaluations", Evaluation),
    ("audit_logs", AuditLog),
]


def transfer_data(
    sqlite_url: str,
    postgres_url: str | None,
    execute: bool = False,
) -> dict[str, dict[str, int]]:
    sqlite_engine = create_engine(sqlite_url)
    pg_engine = create_engine(normalize_database_url(postgres_url)) if postgres_url else None

    summary: dict[str, dict[str, int]] = {}

    with Session(sqlite_engine) as src_session:
        sqlite_inspector = inspect(sqlite_engine)
        project_ws_map: dict[str, str] = {}
        if "projects" in sqlite_inspector.get_table_names():
            for prj in src_session.scalars(select(Project)).all():
                project_ws_map[prj.id] = prj.workspace_id

        if pg_engine is None:
            for table_name, _model_cls in ORDERED_MODELS:
                if table_name not in sqlite_inspector.get_table_names():
                    summary[table_name] = {
                        "source_count": 0,
                        "already_present": 0,
                        "to_insert": 0,
                        "inserted": 0,
                    }
                    continue
                count = src_session.execute(
                    text(f"SELECT COUNT(*) FROM {table_name}")
                ).scalar() or 0
                summary[table_name] = {
                    "source_count": int(count),
                    "already_present": 0,
                    "to_insert": int(count),
                    "inserted": 0,
                }
            return summary

        with Session(pg_engine) as dst_session:
            valid_workspace_ids: set[str] = set(dst_session.scalars(select(Workspace.id)).all())

            for table_name, model_cls in ORDERED_MODELS:
                if table_name not in sqlite_inspector.get_table_names():
                    summary[table_name] = {
                        "source_count": 0,
                        "already_present": 0,
                        "to_insert": 0,
                        "inserted": 0,
                    }
                    continue

                sqlite_cols = {
                    col["name"] for col in sqlite_inspector.get_columns(table_name)
                }
                model_cols = [col.name for col in model_cls.__table__.columns]
                common_cols = [c for c in model_cols if c in sqlite_cols]

                raw_rows = (
                    src_session.execute(
                        text(f"SELECT {', '.join(common_cols)} FROM {table_name}")
                    )
                    .mappings()
                    .all()
                )
                existing_ids = set(dst_session.scalars(select(model_cls.id)).all())

                # For workspaces and users, also check unique slug / email collisions
                existing_slugs: set[str] = set()
                existing_emails: set[str] = set()
                if table_name == "workspaces":
                    existing_slugs = set(dst_session.scalars(select(Workspace.slug)).all())
                elif table_name == "users":
                    existing_emails = {
                        e.lower() for e in dst_session.scalars(select(User.email)).all() if e
                    }

                to_insert_dicts: list[dict[str, Any]] = []
                skipped = 0
                for raw in raw_rows:
                    row_dict = dict(raw)
                    row_id = row_dict.get("id")
                    if row_id in existing_ids:
                        skipped += 1
                        continue
                    if table_name == "workspaces" and row_dict.get("slug") in existing_slugs:
                        skipped += 1
                        continue
                    if (
                        table_name == "users"
                        and str(row_dict.get("email") or "").lower() in existing_emails
                    ):
                        skipped += 1
                        continue

                    # Backfill workspace_id on legacy services rows from parent project
                    if table_name == "services" and not row_dict.get("workspace_id"):
                        row_dict["workspace_id"] = project_ws_map.get(
                            str(row_dict.get("project_id") or "")
                        )

                    # Skip orphan child rows referencing a deleted workspace in SQLite
                    if table_name != "workspaces" and "workspace_id" in model_cols:
                        ws_ref = row_dict.get("workspace_id")
                        if not ws_ref or str(ws_ref) not in valid_workspace_ids:
                            skipped += 1
                            continue

                    if table_name == "workspaces" and row_id:
                        valid_workspace_ids.add(str(row_id))

                    # Backfill unusable password hash on external-auth users if null
                    if table_name == "users" and not row_dict.get("hashed_password"):
                        row_dict["hashed_password"] = EXTERNAL_AUTH_DISABLED_PASSWORD

                    # Parse JSON string columns from raw SQLite rows when needed
                    import json

                    for json_col in (
                        "metadata_json",
                        "parameters",
                        "metrics",
                        "findings",
                        "steps",
                        "recovery_plan",
                        "execution_logs",
                        "details",
                        "embedding",
                    ):
                        if json_col in row_dict and isinstance(row_dict[json_col], str):
                            try:
                                row_dict[json_col] = json.loads(row_dict[json_col])
                            except Exception:
                                pass

                    to_insert_dicts.append(row_dict)

                inserted_count = 0
                if execute and to_insert_dicts:
                    for col_data in to_insert_dicts:
                        dst_session.add(model_cls(**col_data))
                        inserted_count += 1
                    dst_session.flush()

                summary[table_name] = {
                    "source_count": len(raw_rows),
                    "already_present": skipped,
                    "to_insert": len(to_insert_dicts),
                    "inserted": inserted_count,
                }

            if execute:
                dst_session.commit()
            else:
                dst_session.rollback()

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Safe, non-destructive SQLite to PostgreSQL data migration utility."
    )
    parser.add_argument(
        "--sqlite-url",
        default="sqlite:///./backend/recoverysim_dev.db",
        help="Source SQLite database URL",
    )
    parser.add_argument(
        "--postgres-url",
        default=os.getenv("MIGRATION_DATABASE_URL") or os.getenv("DATABASE_URL"),
        help="Target PostgreSQL URL (requires administrative or service role for bulk copy)",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually insert missing rows into PostgreSQL (defaults to read-only dry-run)",
    )
    args = parser.parse_args()

    pg_url = args.postgres_url
    if pg_url and pg_url.startswith("sqlite"):
        pg_url = None

    mode_label = "EXECUTE (NON-DESTRUCTIVE INSERT)" if args.execute else "DRY-RUN (READ-ONLY)"
    print("=" * 72)
    print(f"RECOVERYSIM AI — DATA MIGRATION PLAN ({mode_label})")
    print("=" * 72)

    if args.execute and not pg_url:
        print("[-] ERROR: --execute requires a valid PostgreSQL URL via --postgres-url or MIGRATION_DATABASE_URL.")
        sys.exit(1)

    summary = transfer_data(
        sqlite_url=args.sqlite_url,
        postgres_url=pg_url,
        execute=args.execute,
    )

    print(f"{'Table':<20} | {'Source (SQLite)':<16} | {'Existing (PG)':<14} | {'To Insert':<10} | {'Inserted':<10}")
    print("-" * 72)
    for table_name, stats in summary.items():
        print(
            f"{table_name:<20} | {stats['source_count']:<16} | "
            f"{stats['already_present']:<14} | {stats['to_insert']:<10} | {stats['inserted']:<10}"
        )
    print("=" * 72)


if __name__ == "__main__":
    main()

