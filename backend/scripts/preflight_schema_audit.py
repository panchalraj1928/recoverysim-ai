#!/usr/bin/env python3
"""
RecoverySim AI — Safe Read-Only Database Schema & Migration Pre-Flight Audit.

PURPOSE:
Inspects the target database in STRICT READ-ONLY MODE before any migration or
stamping operations are performed.

DO NOT RUN MIGRATIONS OR STAMP REVISIONS AUTOMATICALLY.
This script never alters the schema, writes rows, or stamps revisions.
It evaluates the existing database state to determine whether:
1. The target database is completely empty (Fresh Installation).
2. The initial schema exists without Alembic version tracking.
3. The database is partially migrated.
4. The database is fully up-to-date.

USAGE:
    python backend/scripts/preflight_schema_audit.py [--url <DATABASE_URL>]
"""

import argparse
import os
import sys
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def get_target_url(cli_url: str | None) -> str:
    url = cli_url or os.getenv("MIGRATION_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        print("[-] ERROR: Target database URL not provided.")
        print(
            "    Specify via --url or MIGRATION_DATABASE_URL / DATABASE_URL environment variables."
        )
        sys.exit(1)
    return url


def audit_database(engine: Engine) -> dict[str, Any]:
    audit_results: dict[str, Any] = {
        "connected": False,
        "is_postgres": False,
        "existing_tables": [],
        "alembic_version": None,
        "extensions": [],
        "users_columns": [],
        "rls_enabled_tables": [],
        "triggers_on_users": [],
    }

    with engine.connect() as conn:
        audit_results["connected"] = True
        dialect_name = engine.dialect.name
        audit_results["is_postgres"] = dialect_name == "postgresql"

        # 1. Inspect existing tables in public schema
        if audit_results["is_postgres"]:
            tables = (
                conn.execute(
                    text(
                        """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                    ORDER BY table_name;
                    """
                    )
                )
                .scalars()
                .all()
            )
        else:
            tables = (
                conn.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
                )
                .scalars()
                .all()
            )

        audit_results["existing_tables"] = list(tables)

        # 2. Check alembic_version table
        if "alembic_version" in audit_results["existing_tables"]:
            ver = conn.execute(text("SELECT version_num FROM alembic_version;")).scalar()
            audit_results["alembic_version"] = ver

        # 3. If PostgreSQL: inspect pg_extension, RLS status, column details, and triggers
        if audit_results["is_postgres"]:
            # Extensions
            exts = (
                conn.execute(text("SELECT extname FROM pg_extension ORDER BY extname;"))
                .scalars()
                .all()
            )
            audit_results["extensions"] = list(exts)

            # Users table columns
            if "users" in audit_results["existing_tables"]:
                cols = conn.execute(
                    text(
                        """
                        SELECT column_name, data_type, is_nullable
                        FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = 'users'
                        ORDER BY ordinal_position;
                        """
                    )
                ).fetchall()
                audit_results["users_columns"] = [
                    {"name": c[0], "type": c[1], "nullable": c[2]} for c in cols
                ]

                # Triggers on users
                trigs = conn.execute(
                    text(
                        """
                        SELECT trigger_name, event_manipulation, action_statement
                        FROM information_schema.triggers
                        WHERE event_object_table = 'users'
                        ORDER BY trigger_name;
                        """
                    )
                ).fetchall()
                audit_results["triggers_on_users"] = [t[0] for t in trigs]

            # RLS enabled tables
            rls_rows = (
                conn.execute(
                    text(
                        """
                    SELECT relname
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity = true
                    ORDER BY relname;
                    """
                    )
                )
                .scalars()
                .all()
            )
            audit_results["rls_enabled_tables"] = list(rls_rows)

    return audit_results


def print_audit_report(results: dict[str, Any]) -> None:
    print("\n" + "=" * 70)
    print("RECOVERYSIM AI — DATABASE PRE-FLIGHT AUDIT REPORT")
    print("=" * 70)
    print(
        f"[*] Engine Dialect:      {'PostgreSQL' if results['is_postgres'] else 'SQLite / Other'}"
    )
    print(f"[*] Alembic Version:     {results['alembic_version'] or '(none recorded)'}")
    print(f"[*] Public Tables Found: {len(results['existing_tables'])}")
    if results["existing_tables"]:
        print(f"    Tables: {', '.join(results['existing_tables'])}")

    if results["is_postgres"]:
        print(f"[*] Extensions:          {', '.join(results['extensions'])}")
        pgvector_present = "vector" in results["extensions"]
        print(
            f"    - pgvector installed: {'YES' if pgvector_present else 'NO (Required before migration)'}"
        )

        user_col_names = [c["name"] for c in results["users_columns"]]
        print(
            f"[*] 'users' Columns:     {', '.join(user_col_names) if user_col_names else '(table does not exist)'}"
        )
        has_supabase_auth = "supabase_auth_user_id" in user_col_names
        print(
            f"    - supabase_auth_user_id: {'PRESENT' if has_supabase_auth else 'ABSENT (requires migration 3b98c1f0d23a)'}"
        )

        print(f"[*] RLS Enabled Tables:  {len(results['rls_enabled_tables'])}")
        if results["rls_enabled_tables"]:
            print(f"    Tables: {', '.join(results['rls_enabled_tables'])}")

        has_immutability_trig = any("immutability" in t for t in results["triggers_on_users"])
        print(
            f"[*] Users Trigger:       {'PRESENT (trg_enforce_user_immutability)' if has_immutability_trig else 'ABSENT (requires rls_policies.sql)'}"
        )

    print("\n" + "-" * 70)
    print("RECOMMENDED MIGRATION PATH:")
    print("-" * 70)

    tables = results["existing_tables"]
    alembic_ver = results["alembic_version"]

    # Scenario 1: Completely empty DB
    if not tables or (len(tables) == 1 and "alembic_version" in tables and not alembic_ver):
        print("[PATH A: FRESH DATABASE]")
        print("  1. Run: alembic upgrade head")
        print("  2. Apply RLS & Triggers: psql -f backend/scripts/rls_policies.sql")

    # Scenario 2: Tables exist but alembic_version is missing (pre-existing unversioned schema)
    elif "workspaces" in tables and not alembic_ver:
        user_col_names = [c["name"] for c in results["users_columns"]]
        if "supabase_auth_user_id" in user_col_names:
            print("[PATH B1: UNVERSIONED DATABASE WITH SUPABASE COLUMNS ALREADY PRESENT]")
            print("  Do NOT run migrations directly without stamping!")
            print("  1. Run: alembic stamp 3b98c1f0d23a")
            print("  2. Apply RLS & Triggers: psql -f backend/scripts/rls_policies.sql")
        else:
            print("[PATH B2: UNVERSIONED INITIAL SCHEMA (Missing supabase_auth_user_id)]")
            print("  1. Stamp initial migration: alembic stamp 07442ea18c41")
            print("  2. Upgrade to head: alembic upgrade head")
            print("  3. Apply RLS & Triggers: psql -f backend/scripts/rls_policies.sql")

    # Scenario 3: Alembic version recorded as initial migration
    elif alembic_ver == "07442ea18c41":
        print("[PATH C: INITIAL SCHEMA RECORDED]")
        print("  1. Upgrade to head: alembic upgrade head")
        print("  2. Apply RLS & Triggers: psql -f backend/scripts/rls_policies.sql")

    # Scenario 4: Already at head
    elif alembic_ver == "3b98c1f0d23a":
        print("[PATH D: FULLY UP-TO-DATE ON ALEMBIC REVISIONS]")
        print("  1. Verify RLS & Triggers are applied: psql -f backend/scripts/rls_policies.sql")
        print("  2. No Alembic migrations needed.")

    else:
        print(f"[PATH E: UNKNOWN / INTERMEDIATE REVISION: {alembic_ver}]")
        print("  Inspect migration history manually with: alembic history")

    print("=" * 70 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read-only pre-flight audit for RecoverySim AI database."
    )
    parser.add_argument(
        "--url", help="Database URL to audit (defaults to MIGRATION_DATABASE_URL or DATABASE_URL)"
    )
    args = parser.parse_args()

    url = get_target_url(args.url)
    engine = create_engine(
        url, execution_options={"isolation_level": "AUTOCOMMIT", "readonly": True}
    )

    try:
        results = audit_database(engine)
        print_audit_report(results)
    except Exception as e:
        print(f"[-] Pre-flight audit failed with error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
