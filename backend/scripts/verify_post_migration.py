#!/usr/bin/env python3
"""
RecoverySim AI — Post-Migration Comprehensive Verification Script.

STRICT READ-ONLY VERIFICATION:
Verifies that all tables, extensions, RLS policies, triggers, and the Alembic
head revision exist and match expected definitions on the target PostgreSQL database.
Enforces default_transaction_read_only=on at the server level.
"""

import argparse
import getpass
import sys
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine

EXPECTED_APP_TABLES = {
    "workspaces",
    "users",
    "projects",
    "services",
    "documents",
    "document_chunks",
    "runbooks",
    "simulations",
    "incidents",
    "evaluations",
    "audit_logs",
}
EXPECTED_BASE_TABLES = EXPECTED_APP_TABLES | {"alembic_version"}

EXPECTED_POLICIES = {
    ("workspaces", "workspaces_select_policy"),
    ("workspaces", "workspaces_update_policy"),
    ("workspaces", "workspaces_insert_policy"),
    ("workspaces", "workspaces_delete_policy"),
    ("users", "users_select_policy"),
    ("users", "users_insert_policy"),
    ("users", "users_update_policy"),
    ("users", "users_delete_policy"),
    ("projects", "projects_isolation_policy"),
    ("services", "services_isolation_policy"),
    ("documents", "documents_isolation_policy"),
    ("document_chunks", "document_chunks_isolation_policy"),
    ("runbooks", "runbooks_isolation_policy"),
    ("simulations", "simulations_isolation_policy"),
    ("incidents", "incidents_isolation_policy"),
    ("evaluations", "evaluations_isolation_policy"),
    ("audit_logs", "audit_logs_select_policy"),
    ("audit_logs", "audit_logs_insert_policy"),
}

EXPECTED_HEAD_REVISION = "c4a1e8f29d10"


def verify_database(engine: Engine) -> dict[str, Any]:
    report: dict[str, Any] = {"passed": True, "checks": {}}

    with engine.connect() as conn:
        # 1. Read-only verification
        ro_status = conn.execute(text("SHOW default_transaction_read_only;")).scalar()
        report["checks"]["read_only"] = {
            "status": ro_status == "on",
            "value": ro_status,
        }
        if ro_status != "on":
            report["passed"] = False

        # 2. Alembic version
        ver = conn.execute(text("SELECT version_num FROM alembic_version;")).scalar()
        report["checks"]["alembic_version"] = {
            "status": ver == EXPECTED_HEAD_REVISION,
            "expected": EXPECTED_HEAD_REVISION,
            "actual": ver,
        }
        if ver != EXPECTED_HEAD_REVISION:
            report["passed"] = False

        # 3. Base Tables & Views
        rows = conn.execute(
            text(
                "SELECT table_name, table_type FROM information_schema.tables "
                "WHERE table_schema = 'public' ORDER BY table_name;"
            )
        ).fetchall()
        base_tables = {r[0] for r in rows if r[1] == "BASE TABLE"}
        views = {r[0] for r in rows if r[1] != "BASE TABLE"}

        missing_tables = EXPECTED_BASE_TABLES - base_tables
        extra_tables = base_tables - EXPECTED_BASE_TABLES

        report["checks"]["base_tables"] = {
            "status": len(missing_tables) == 0 and len(extra_tables) == 0,
            "count": len(base_tables),
            "expected_count": len(EXPECTED_BASE_TABLES),
            "missing": sorted(missing_tables),
            "extra": sorted(extra_tables),
            "found": sorted(base_tables),
        }
        report["checks"]["views"] = {
            "status": len(views) == 0,
            "count": len(views),
            "found": sorted(views),
        }
        if missing_tables or extra_tables or views:
            report["passed"] = False

        # 4. Vector Extension
        ext = conn.execute(
            text(
                "SELECT e.extname, e.extversion, n.nspname FROM pg_extension e "
                "JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'vector';"
            )
        ).fetchone()
        report["checks"]["vector_extension"] = {
            "status": ext is not None,
            "name": ext[0] if ext else None,
            "version": ext[1] if ext else None,
            "schema": ext[2] if ext else None,
        }
        if not ext:
            report["passed"] = False

        # 5. RLS Enabled on all 11 application tables
        rls_rows = (
            conn.execute(
                text(
                    "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity = true "
                    "ORDER BY relname;"
                )
            )
            .scalars()
            .all()
        )
        found_rls = set(rls_rows)
        missing_rls = EXPECTED_APP_TABLES - found_rls
        extra_rls = found_rls - EXPECTED_APP_TABLES

        report["checks"]["rls_tables"] = {
            "status": len(missing_rls) == 0 and len(extra_rls) == 0,
            "count": len(found_rls),
            "expected_count": len(EXPECTED_APP_TABLES),
            "missing": sorted(missing_rls),
            "extra": sorted(extra_rls),
        }
        if missing_rls or extra_rls:
            report["passed"] = False

        # 6. Exact 18 RLS Policies
        pol_rows = conn.execute(
            text(
                "SELECT tablename, policyname FROM pg_policies "
                "WHERE schemaname = 'public' ORDER BY tablename, policyname;"
            )
        ).fetchall()
        found_policies = {(r[0], r[1]) for r in pol_rows}
        missing_policies = EXPECTED_POLICIES - found_policies
        extra_policies = found_policies - EXPECTED_POLICIES

        report["checks"]["policies"] = {
            "status": len(missing_policies) == 0 and len(extra_policies) == 0,
            "count": len(found_policies),
            "expected_count": len(EXPECTED_POLICIES),
            "missing": sorted([f"{t}.{p}" for t, p in missing_policies]),
            "extra": sorted([f"{t}.{p}" for t, p in extra_policies]),
        }
        if missing_policies or extra_policies:
            report["passed"] = False

        # 7. User Immutability Trigger
        trig = conn.execute(
            text(
                "SELECT trigger_name, event_manipulation, action_timing FROM information_schema.triggers "
                "WHERE event_object_table = 'users' AND trigger_name = 'trg_enforce_user_immutability';"
            )
        ).fetchone()
        trig_ok = trig is not None and trig[1] == "UPDATE" and trig[2] == "BEFORE"
        report["checks"]["immutability_trigger"] = {
            "status": trig_ok,
            "name": trig[0] if trig else None,
            "event": trig[1] if trig else None,
            "timing": trig[2] if trig else None,
        }
        if not trig_ok:
            report["passed"] = False

    return report


def print_verification_report(report: dict[str, Any]) -> None:
    print("\n" + "=" * 70)
    print("RECOVERYSIM AI — POST-MIGRATION VERIFICATION AUDIT")
    print("=" * 70)

    checks = report["checks"]

    # 1. Read-Only
    ro = checks["read_only"]
    print(f"[*] Read-Only Session Enforced: {'PASS' if ro['status'] else 'FAIL'} ({ro['value']})")

    # 2. Alembic Version
    av = checks["alembic_version"]
    print(
        f"[*] Alembic Head Version:      {'PASS' if av['status'] else 'FAIL'} "
        f"(Found: {av['actual']}, Expected: {av['expected']})"
    )

    # 3. Tables & Views
    bt = checks["base_tables"]
    vw = checks["views"]
    print(
        f"[*] Public Base Tables:         {'PASS' if bt['status'] else 'FAIL'} "
        f"({bt['count']}/{bt['expected_count']})"
    )
    if bt["missing"]:
        print(f"    [-] Missing Tables: {', '.join(bt['missing'])}")
    if bt["extra"]:
        print(f"    [!] Extra Tables: {', '.join(bt['extra'])}")
    print(
        f"[*] Public Views:               {'PASS' if vw['status'] else 'FAIL'} ({vw['count']} found)"
    )

    # 4. Extension
    vx = checks["vector_extension"]
    ext_desc = (
        f"{vx['name']} v{vx['version']} in schema '{vx['schema']}'" if vx["status"] else "ABSENT"
    )
    print(f"[*] pgvector Extension:         {'PASS' if vx['status'] else 'FAIL'} ({ext_desc})")

    # 5. RLS Tables
    rls = checks["rls_tables"]
    print(
        f"[*] RLS-Enabled Tables:         {'PASS' if rls['status'] else 'FAIL'} "
        f"({rls['count']}/{rls['expected_count']})"
    )
    if rls["missing"]:
        print(f"    [-] Missing RLS: {', '.join(rls['missing'])}")

    # 6. Policies
    pol = checks["policies"]
    print(
        f"[*] RLS Policies:               {'PASS' if pol['status'] else 'FAIL'} "
        f"({pol['count']}/{pol['expected_count']})"
    )
    if pol["missing"]:
        print(f"    [-] Missing Policies: {', '.join(pol['missing'])}")
    if pol["extra"]:
        print(f"    [!] Extra Policies: {', '.join(pol['extra'])}")

    # 7. Trigger
    tr = checks["immutability_trigger"]
    trig_desc = f"{tr['timing']} {tr['event']} on public.users" if tr["status"] else "ABSENT"
    print(f"[*] User Immutability Trigger:  {'PASS' if tr['status'] else 'FAIL'} ({trig_desc})")

    print("=" * 70)
    if report["passed"]:
        print("[+] STATUS: ALL POST-MIGRATION VERIFICATION CHECKS PASSED PERFECTLY!")
    else:
        print("[-] STATUS: VERIFICATION FAILED. DO NOT PROCEED TO APPLICATION CUTOVER.")
    print("=" * 70 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read-only post-migration verification for RecoverySim AI database."
    )
    parser.add_argument("--url", help="Direct database connection URL")
    args = parser.parse_args()

    raw_pass = None
    if args.url:
        target_url = args.url
    else:
        db_pass = getpass.getpass("Enter Supabase Database Password: ")
        if not db_pass:
            print("[-] Error: Password cannot be empty.")
            sys.exit(1)
        raw_pass = db_pass
        url_obj = URL.create(
            drivername="postgresql+psycopg",
            username="postgres",
            password=db_pass,
            host="db.wopmempdlkevhvlyjrsx.supabase.co",
            port=5432,
            database="postgres",
            query={
                "options": "-c default_transaction_read_only=on",
                "sslmode": "require",
            },
        )
        del db_pass
        target_url = url_obj.render_as_string(hide_password=False)
        print(f"[+] Target Endpoint: {url_obj.render_as_string(hide_password=True)}")

    engine = None
    try:
        engine = create_engine(
            target_url,
            execution_options={"isolation_level": "AUTOCOMMIT"},
            connect_args={"connect_timeout": 5},
        )
        report = verify_database(engine)
        print_verification_report(report)
        if not report["passed"]:
            sys.exit(1)
    except Exception as e:
        err_msg = str(e).replace(raw_pass, "******") if raw_pass else str(e)
        print(f"[-] Verification audit failed: {type(e).__name__}: {err_msg}")
        sys.exit(1)
    finally:
        if engine is not None:
            engine.dispose()
        del raw_pass


if __name__ == "__main__":
    main()
