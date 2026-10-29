import io
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.unit.test_parsers import generate_pdf_bytes


def test_complete_demo_user_journey(client: TestClient, db_session: Session):
    """
    PORTFOLIO & DEMO ACCEPTANCE: Complete End-to-End User Journey.
    1. Register user & auto-create dedicated demo workspace.
    2. Upload valid text-based PDF runbook.
    3. Confirm document processing, chunking, and 'indexed' status.
    4. Query knowledge base with an answerable question -> verify grounded answer with citations.
    5. Query knowledge base with an unrelated question -> verify insufficient evidence contract.
    6. Verify empty model responses remain ungrounded with 0 citations.
    7. Verify cross-workspace isolation -> second workspace cannot access or cite first workspace's PDF.
    """
    # -------------------------------------------------------------------------
    # Step 1: User Registration & Workspace Creation
    # -------------------------------------------------------------------------
    reg_payload = {
        "email": "dr_operator@resilience.io",
        "password": "SecurePassword2026!",
        "full_name": "Resilience Operator",
        "workspace_name": "Cloud Resiliency Operations",
    }
    reg_resp = client.post("/api/v1/auth/register", json=reg_payload)
    assert reg_resp.status_code == 201, f"Registration failed: {reg_resp.text}"
    auth_data = reg_resp.json()
    token = auth_data["access_token"]
    workspace_id = auth_data["workspace_id"]
    headers = {"Authorization": f"Bearer {token}"}

    assert token is not None
    assert workspace_id is not None

    # -------------------------------------------------------------------------
    # Step 2: Upload Valid Text-Based PDF
    # -------------------------------------------------------------------------
    pdf_content = (
        "Postgres High Availability Failover Runbook:\n"
        "1. Check replication lag on read replica nodes using pg_stat_replication.\n"
        "2. If primary node is unresponsive, execute pg_ctl promote on replica-01.\n"
        "3. Reconfigure connection poolers (PgBouncer) to route writes to the new primary.\n"
        "4. Validate gateway health endpoint at /healthz/readiness."
    )
    pdf_bytes = generate_pdf_bytes([pdf_content])

    upload_files = {
        "file": (
            "postgres_failover_runbook.pdf",
            io.BytesIO(pdf_bytes),
            "application/pdf",
        )
    }
    upload_data = {"title": "Postgres High Availability Failover Runbook"}

    upload_resp = client.post(
        "/api/v1/documents/upload",
        files=upload_files,
        data=upload_data,
        headers=headers,
    )
    assert upload_resp.status_code == 201, f"Upload failed: {upload_resp.text}"
    doc_data = upload_resp.json()
    doc_id = doc_data["id"]

    # -------------------------------------------------------------------------
    # Step 3: Confirm Document Processing and Indexing
    # -------------------------------------------------------------------------
    assert doc_data["title"] == "Postgres High Availability Failover Runbook"
    assert doc_data["status"] == "indexed"
    assert doc_data["file_type"] == ".pdf"
    assert doc_data["chunk_count"] > 0
    assert doc_data["checksum_sha256"] is not None

    # Retrieve detailed document representation with indexed chunks
    detail_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail_data = detail_resp.json()
    assert len(detail_data["chunks"]) == doc_data["chunk_count"]
    assert "pg_ctl promote" in detail_data["chunks"][0]["content"]

    # -------------------------------------------------------------------------
    # Step 4: Ask Answerable Question & Verify Grounded Answer with Citations
    # -------------------------------------------------------------------------
    query_payload = {
        "query": "How do you promote the read replica during a primary node outage?",
        "top_k": 3,
        "similarity_threshold": 0.5,
    }
    query_resp = client.post("/api/v1/knowledge/query", json=query_payload, headers=headers)
    assert query_resp.status_code == 200
    query_data = query_resp.json()

    assert query_data["grounded"] is True
    assert query_data["missing_evidence"] is False
    assert len(query_data["citations"]) > 0

    citation = query_data["citations"][0]
    assert citation["document_id"] == doc_id
    assert citation["document_title"] == "Postgres High Availability Failover Runbook"
    assert "pg_ctl promote" in citation["snippet"] or "failover" in citation["snippet"].lower()

    # -------------------------------------------------------------------------
    # Step 5: Ask Unrelated Question & Verify Insufficient-Evidence Contract
    # -------------------------------------------------------------------------
    # Query with empty document_ids filter to emulate completely unanswerable/out-of-scope query
    unrelated_payload = {
        "query": "What is the orbital trajectory calculation for satellite constellation uplink?",
        "top_k": 3,
        "similarity_threshold": 0.8,
        "document_ids": [],
    }
    unrelated_resp = client.post(
        "/api/v1/knowledge/query",
        json=unrelated_payload,
        headers=headers,
    )
    assert unrelated_resp.status_code == 200
    unrelated_data = unrelated_resp.json()

    assert unrelated_data["grounded"] is False
    assert unrelated_data["missing_evidence"] is True
    assert unrelated_data["citations"] == []
    assert "Insufficient operational evidence" in unrelated_data["answer"]

    # -------------------------------------------------------------------------
    # Step 6: Verify Empty Model Responses Remain Ungrounded
    # -------------------------------------------------------------------------
    with patch("app.rag.generator.AnswerGenerator.generate_answer") as mock_gen:
        mock_gen.return_value = ("", [], False, True)
        empty_query_resp = client.post(
            "/api/v1/knowledge/query",
            json={"query": "How to failover?"},
            headers=headers,
        )
        assert empty_query_resp.status_code == 200
        empty_data = empty_query_resp.json()
        assert empty_data["grounded"] is False
        assert empty_data["missing_evidence"] is True
        assert empty_data["citations"] == []
        assert empty_data["answer"] == ""

    # -------------------------------------------------------------------------
    # Step 7: Verify Multi-Tenant Workspace Isolation
    # -------------------------------------------------------------------------
    # Register an engineer in a completely distinct workspace
    reg_tenant2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "competitor@external-org.com",
            "password": "Password12345!",
            "full_name": "External Auditor",
            "workspace_name": "External Tenant B",
        },
    )
    assert reg_tenant2.status_code == 201
    token_tenant2 = reg_tenant2.json()["access_token"]
    headers_tenant2 = {"Authorization": f"Bearer {token_tenant2}"}

    # Tenant 2 attempts to list documents: must NOT see Tenant 1's PDF
    docs_tenant2 = client.get("/api/v1/documents/", headers=headers_tenant2)
    assert docs_tenant2.status_code == 200
    doc_ids_tenant2 = [d["id"] for d in docs_tenant2.json()]
    assert doc_id not in doc_ids_tenant2

    # Tenant 2 attempts to retrieve Tenant 1's document by ID: must return 404
    doc_access_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers_tenant2)
    assert doc_access_resp.status_code == 404

    # Tenant 2 attempts to query Tenant 1's document: must receive 0 citations
    cross_rag_resp = client.post(
        "/api/v1/knowledge/query",
        json={"query": "How to execute pg_ctl promote?", "document_ids": [doc_id]},
        headers=headers_tenant2,
    )
    assert cross_rag_resp.status_code == 200
    cross_rag_data = cross_rag_resp.json()
    assert cross_rag_data["grounded"] is False
    assert cross_rag_data["missing_evidence"] is True
    assert cross_rag_data["citations"] == []
