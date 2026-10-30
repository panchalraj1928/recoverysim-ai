import io
import uuid

from fastapi.testclient import TestClient


def test_document_upload_and_retrieve(client: TestClient, auth_headers: dict):
    # Upload test markdown document
    file_content = b"# Emergency Procedure\n\nStep 1: Check metrics.\n\nStep 2: Failover."
    files = {"file": ("runbook.md", io.BytesIO(file_content), "text/markdown")}
    data = {"title": "Emergency Runbook"}

    upload_resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=auth_headers,
    )
    assert upload_resp.status_code == 201
    doc = upload_resp.json()
    assert doc["title"] == "Emergency Runbook"
    assert doc["status"] == "indexed"
    assert doc["chunk_count"] > 0
    doc_id = doc["id"]

    # Get document with chunks
    detail_resp = client.get(f"/api/v1/documents/{doc_id}", headers=auth_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["chunks"]) > 0

    # Delete document
    del_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=auth_headers)
    assert del_resp.status_code == 200


def test_pdf_document_upload_and_indexing(client: TestClient, auth_headers: dict):
    from tests.unit.test_parsers import generate_pdf_bytes

    pdf_content = generate_pdf_bytes(["Operational Failover Runbook Page 1", "Verification Page 2"])
    files = {"file": ("runbook.pdf", io.BytesIO(pdf_content), "application/pdf")}
    data = {"title": "PDF Runbook"}

    resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=auth_headers,
    )
    assert resp.status_code == 201
    doc = resp.json()
    assert doc["title"] == "PDF Runbook"
    assert doc["status"] == "indexed"
    assert doc["chunk_count"] > 0

    # Retrieve and verify chunks contain PDF text
    detail_resp = client.get(f"/api/v1/documents/{doc['id']}", headers=auth_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["chunks"]) > 0
    full_indexed_text = " ".join(c["content"] for c in detail["chunks"])
    assert "Operational Failover Runbook Page 1" in full_indexed_text

    # Clean up test document
    del_resp = client.delete(f"/api/v1/documents/{doc['id']}", headers=auth_headers)
    assert del_resp.status_code == 200


def test_malformed_pdf_upload_rejected(client: TestClient, auth_headers: dict):
    title = f"Broken Runbook {uuid.uuid4().hex[:8]}"
    malformed_bytes = b"garbage invalid non-pdf header stream data"
    files = {"file": ("broken.pdf", io.BytesIO(malformed_bytes), "application/pdf")}
    data = {"title": title}

    resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=auth_headers,
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "DOCUMENT_PROCESSING_FAILED"
    assert "Malformed or unreadable PDF document" in body["error"]["message"]

    # Verify the persisted document has status="failed" and zero chunks
    list_resp = client.get("/api/v1/documents/", headers=auth_headers)
    assert list_resp.status_code == 200
    matching_docs = [d for d in list_resp.json() if d["title"] == title]
    assert len(matching_docs) == 1
    failed_doc = matching_docs[0]
    assert failed_doc["status"] == "failed"
    assert failed_doc["chunk_count"] == 0

    # Verify detail endpoint reflects status="failed" and 0 chunks
    detail_resp = client.get(f"/api/v1/documents/{failed_doc['id']}", headers=auth_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "failed"
    assert detail["chunk_count"] == 0
    assert len(detail["chunks"]) == 0

    # Clean up test document
    del_resp = client.delete(f"/api/v1/documents/{failed_doc['id']}", headers=auth_headers)
    assert del_resp.status_code == 200


def test_blank_pdf_upload_rejected(client: TestClient, auth_headers: dict):
    from tests.unit.test_parsers import generate_pdf_bytes

    title = f"Blank Runbook {uuid.uuid4().hex[:8]}"
    blank_pdf = generate_pdf_bytes([""])
    files = {"file": ("blank.pdf", io.BytesIO(blank_pdf), "application/pdf")}
    data = {"title": title}

    resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=auth_headers,
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "DOCUMENT_PROCESSING_FAILED"
    assert "no extractable text" in body["error"]["message"]

    # Verify the persisted document has status="failed" and zero chunks
    list_resp = client.get("/api/v1/documents/", headers=auth_headers)
    assert list_resp.status_code == 200
    matching_docs = [d for d in list_resp.json() if d["title"] == title]
    assert len(matching_docs) == 1
    failed_doc = matching_docs[0]
    assert failed_doc["status"] == "failed"
    assert failed_doc["chunk_count"] == 0

    # Verify detail endpoint reflects status="failed" and 0 chunks
    detail_resp = client.get(f"/api/v1/documents/{failed_doc['id']}", headers=auth_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "failed"
    assert detail["chunk_count"] == 0
    assert len(detail["chunks"]) == 0

    # Clean up test document
    del_resp = client.delete(f"/api/v1/documents/{failed_doc['id']}", headers=auth_headers)
    assert del_resp.status_code == 200


def test_document_upload_embedding_failure_marks_failed_and_preserves_cors(
    client: TestClient, auth_headers: dict, monkeypatch
):
    from app.core.exceptions import RecoverySimException
    from app.rag.embeddings import EmbeddingService

    title = f"Failing Runbook {uuid.uuid4().hex[:8]}"
    file_content = b"# Failing Runbook\n\nProcedure steps here."
    files = {"file": ("fail_runbook.md", io.BytesIO(file_content), "text/markdown")}
    data = {"title": title}

    def failing_embeddings(*args, **kwargs):
        raise RecoverySimException(
            "OpenAI authentication failed for embeddings. Please verify your OPENAI_API_KEY.",
            code="LLM_AUTHENTICATION_ERROR",
            status_code=502,
        )

    monkeypatch.setattr(EmbeddingService, "generate_embeddings", failing_embeddings)

    headers = dict(auth_headers)
    headers["Origin"] = "http://localhost:3000"

    resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=headers,
    )
    assert resp.status_code == 502
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert resp.headers.get("access-control-allow-credentials") == "true"
    body = resp.json()
    assert body["error"]["code"] == "LLM_AUTHENTICATION_ERROR"
    assert "OpenAI authentication failed" in body["error"]["message"]

    # Verify document in DB is marked as 'failed'
    list_resp = client.get("/api/v1/documents/", headers=auth_headers)
    assert list_resp.status_code == 200
    matching = [d for d in list_resp.json() if d["title"] == title]
    assert len(matching) == 1
    assert matching[0]["status"] == "failed"
    assert matching[0]["chunk_count"] == 0

    # Clean up test document
    del_resp = client.delete(f"/api/v1/documents/{matching[0]['id']}", headers=auth_headers)
    assert del_resp.status_code == 200


def test_unhandled_500_exception_retains_cors_headers(
    client: TestClient, auth_headers: dict, monkeypatch
):
    from app.services.document_service import DocumentService

    def crashing_list(*args, **kwargs):
        raise RuntimeError("Simulated unhandled server crash")

    monkeypatch.setattr(DocumentService, "list_documents", crashing_list)

    headers = dict(auth_headers)
    headers["Origin"] = "http://localhost:3000"

    test_client = TestClient(client.app, raise_server_exceptions=False)
    resp = test_client.get("/api/v1/documents/", headers=headers)
    assert resp.status_code == 500
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert resp.headers.get("access-control-allow-credentials") == "true"
    body = resp.json()
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"


def test_document_upload_rate_limiting_enforced(
    client: TestClient, auth_headers: dict, monkeypatch
):
    from app.core.config import settings
    from app.core.rate_limit import rate_limiter

    rate_limiter.reset()
    monkeypatch.setattr(settings, "UPLOAD_RATE_LIMIT_PER_MINUTE", 2)

    headers = dict(auth_headers)
    headers["Origin"] = "http://localhost:3000"

    def make_upload(title: str):
        files = {"file": ("rate.md", io.BytesIO(b"# Rate limit test"), "text/markdown")}
        return client.post(
            "/api/v1/documents/upload", files=files, data={"title": title}, headers=headers
        )

    # First upload - OK
    r1 = make_upload(f"Doc 1 {uuid.uuid4().hex[:6]}")
    assert r1.status_code == 201

    # Second upload - OK
    r2 = make_upload(f"Doc 2 {uuid.uuid4().hex[:6]}")
    assert r2.status_code == 201

    # Third upload - Exceeds limit (2 per minute)
    r3 = make_upload(f"Doc 3 {uuid.uuid4().hex[:6]}")
    assert r3.status_code == 429
    assert r3.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "retry-after" in r3.headers
    assert int(r3.headers["retry-after"]) > 0
    body = r3.json()
    assert body["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert "Rate limit exceeded" in body["error"]["message"]

    # Clean up
    rate_limiter.reset()
    client.delete(f"/api/v1/documents/{r1.json()['id']}", headers=auth_headers)
    client.delete(f"/api/v1/documents/{r2.json()['id']}", headers=auth_headers)


def test_document_upload_upstream_quota_exhausted_returns_502(
    client: TestClient, auth_headers: dict, monkeypatch
):
    from app.core.exceptions import RecoverySimException
    from app.rag.embeddings import EmbeddingService

    title = f"Quota Test {uuid.uuid4().hex[:8]}"
    files = {"file": ("quota.md", io.BytesIO(b"# Quota Test"), "text/markdown")}
    data = {"title": title}

    def quota_failing_embeddings(*args, **kwargs):
        raise RecoverySimException(
            "OpenAI credit balance exhausted: insufficient quota remaining. Please add credits at platform.openai.com/settings/organization/billing.",
            code="LLM_QUOTA_EXHAUSTED",
            status_code=502,
            details={"provider": "openai", "error_code": "credit_balance_exhausted"},
        )

    monkeypatch.setattr(EmbeddingService, "generate_embeddings", quota_failing_embeddings)

    headers = dict(auth_headers)
    headers["Origin"] = "http://localhost:3000"

    resp = client.post("/api/v1/documents/upload", files=files, data=data, headers=headers)
    assert resp.status_code == 502
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    body = resp.json()
    assert body["error"]["code"] == "LLM_QUOTA_EXHAUSTED"
    assert "credit balance exhausted" in body["error"]["message"]

    # Verify document in DB is marked as 'failed' and not left as pending
    list_resp = client.get("/api/v1/documents/", headers=auth_headers)
    matching = [d for d in list_resp.json() if d["title"] == title]
    assert len(matching) == 1
    assert matching[0]["status"] == "failed"
    client.delete(f"/api/v1/documents/{matching[0]['id']}", headers=auth_headers)


def test_document_reindex_preserves_original_chunk_text_and_audits(
    client: TestClient, auth_headers: dict
):
    """
    Verifies that POST /api/v1/ingestion/reindex preserves the original document chunk text
    and recomputes embeddings in-place instead of overwriting chunks with dummy title/filename text.
    Also verifies cross-workspace isolation on reindex and audit log persistence.
    """
    original_body = (
        "# Primary Database Failover Runbook\n\n"
        "1. Verify replication lag on replica-01 using pg_stat_replication.\n"
        "2. Promote replica-01 with pg_ctl promote and update PgBouncer routing."
    )
    files = {
        "file": ("failover_guide.md", io.BytesIO(original_body.encode("utf-8")), "text/markdown")
    }
    upload_resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data={"title": "Primary DB Failover Runbook"},
        headers=auth_headers,
    )
    assert upload_resp.status_code == 201
    doc_id = upload_resp.json()["id"]

    # Trigger reindex endpoint
    reindex_resp = client.post(
        "/api/v1/ingestion/reindex",
        json={"document_id": doc_id},
        headers=auth_headers,
    )
    assert reindex_resp.status_code == 200
    reindex_data = reindex_resp.json()
    assert reindex_data["status"] == "indexed"
    assert reindex_data["chunks_created"] >= 1

    # Verify original chunk content is intact
    detail_resp = client.get(f"/api/v1/documents/{doc_id}", headers=auth_headers)
    assert detail_resp.status_code == 200
    chunks = detail_resp.json()["chunks"]
    combined_text = " ".join(c["content"] for c in chunks)
    assert "pg_stat_replication" in combined_text
    assert "pg_ctl promote" in combined_text

    # Cross-workspace isolation: another tenant cannot reindex this document
    other_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"other_{uuid.uuid4().hex[:6]}@isolated.io",
            "password": "StrongPassword123!",
            "full_name": "Other Tenant",
            "workspace_name": "Isolated Tenant WS",
        },
    )
    assert other_reg.status_code == 201
    other_headers = {"Authorization": f"Bearer {other_reg.json()['access_token']}"}
    cross_reindex = client.post(
        "/api/v1/ingestion/reindex",
        json={"document_id": doc_id},
        headers=other_headers,
    )
    assert cross_reindex.status_code == 404

    # Clean up and verify audit logs
    del_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=auth_headers)
    assert del_resp.status_code == 200

    audit_resp = client.get("/api/v1/audit-logs/", headers=auth_headers)
    assert audit_resp.status_code == 200
    actions = [entry["action"] for entry in audit_resp.json()]
    assert "document.uploaded" in actions
    assert "document.reindexed" in actions
    assert "document.deleted" in actions
