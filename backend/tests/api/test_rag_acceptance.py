import io

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.models.user import User
from app.models.workspace import Workspace
from tests.unit.test_parsers import generate_pdf_bytes


def test_api_pdf_upload_and_rag_grounded_answer(client: TestClient, auth_headers: dict):
    """
    ACCEPTANCE TEST:
    1. Upload valid text-based PDF runbook.
    2. Confirm ingestion and chunk creation.
    3. Query using a question answered by the document.
    4. Confirm grounded answer and valid source citations.
    """
    pdf_text = "Postgres Recovery Runbook: To promote replica, execute pg_ctl promote and update pool endpoints."
    pdf_bytes = generate_pdf_bytes([pdf_text])

    files = {"file": ("dr_runbook.pdf", io.BytesIO(pdf_bytes), "application/pdf")}
    data = {"title": "Postgres Recovery Runbook"}

    # 1. Upload & Index
    upload_resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=auth_headers,
    )
    assert upload_resp.status_code == 201
    doc = upload_resp.json()
    assert doc["title"] == "Postgres Recovery Runbook"
    assert doc["status"] == "indexed"
    assert doc["chunk_count"] > 0
    doc_id = doc["id"]

    # 2. Query Knowledge Base
    query_resp = client.post(
        "/api/v1/knowledge/query",
        json={"query": "How to execute pg_ctl promote for Postgres failover?", "top_k": 3},
        headers=auth_headers,
    )
    assert query_resp.status_code == 200
    res = query_resp.json()

    assert res["grounded"] is True
    assert res["missing_evidence"] is False
    assert len(res["citations"]) > 0

    # Verify citation refers to uploaded document and contains text snippet
    citation = res["citations"][0]
    assert citation["document_id"] == doc_id
    assert citation["document_title"] == "Postgres Recovery Runbook"
    assert citation["chunk_index"] == 0
    assert "pg_ctl promote" in citation["snippet"]


def test_api_unrelated_query_insufficient_evidence(client: TestClient, db_session: Session):
    """
    ACCEPTANCE TEST:
    Verifies that querying a workspace with no relevant documents returns
    the established insufficient-evidence contract.
    """
    # Create empty workspace with fresh user
    empty_ws = Workspace(name="Empty RAG WS", slug="empty-rag-ws")
    db_session.add(empty_ws)
    db_session.commit()

    user = User(
        workspace_id=empty_ws.id,
        email="empty_ws_user@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    db_session.add(user)
    db_session.commit()

    token = create_access_token(subject=user.id, workspace_id=empty_ws.id, role="engineer")
    headers = {"Authorization": f"Bearer {token}"}

    query_resp = client.post(
        "/api/v1/knowledge/query",
        json={"query": "How to configure quantum encrypted satellite uplink?", "top_k": 3},
        headers=headers,
    )
    assert query_resp.status_code == 200
    res = query_resp.json()

    assert res["grounded"] is False
    assert res["missing_evidence"] is True
    assert res["citations"] == []
    assert "Insufficient operational evidence" in res["answer"]


def test_api_workspace_isolation_in_rag_retrieval(client: TestClient, db_session: Session):
    """
    ACCEPTANCE TEST:
    Verifies Workspace A cannot retrieve or cite documents belonging to Workspace B.
    """
    # 1. Setup Workspace A
    ws_a = Workspace(name="WS A Acceptance", slug="ws-a-acc")
    db_session.add(ws_a)
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="user_a_acc@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    db_session.add(user_a)
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 2. Setup Workspace B and upload confidential document
    ws_b = Workspace(name="WS B Acceptance", slug="ws-b-acc")
    db_session.add(ws_b)
    db_session.commit()

    user_b = User(
        workspace_id=ws_b.id,
        email="user_b_acc@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    db_session.add(user_b)
    db_session.commit()

    token_b = create_access_token(subject=user_b.id, workspace_id=ws_b.id, role="engineer")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    secret_pdf = generate_pdf_bytes(
        ["Confidential Vault Token: correct-horse-battery-staple-998877."]
    )
    files_b = {"file": ("secret.pdf", io.BytesIO(secret_pdf), "application/pdf")}
    upload_b = client.post(
        "/api/v1/documents/upload",
        files=files_b,
        data={"title": "Classified Vault Docs"},
        headers=headers_b,
    )
    assert upload_b.status_code == 201

    # 3. User A queries for Workspace B's secret
    query_resp = client.post(
        "/api/v1/knowledge/query",
        json={"query": "What is the Confidential Vault Token?"},
        headers=headers_a,
    )
    assert query_resp.status_code == 200
    res = query_resp.json()

    # User A MUST receive insufficient evidence and 0 citations from Workspace B
    assert res["grounded"] is False
    assert res["missing_evidence"] is True
    assert res["citations"] == []
    assert "correct-horse-battery-staple-998877" not in res["answer"]


def test_api_malformed_pdf_returns_422_contract(client: TestClient, auth_headers: dict):
    """
    ACCEPTANCE TEST:
    Verifies that malformed or corrupted PDFs return HTTP 422 with DOCUMENT_PROCESSING_FAILED.
    """
    malformed_bytes = b"%PDF-1.4 broken corrupted invalid non-pdf byte sequence"
    files = {"file": ("broken.pdf", io.BytesIO(malformed_bytes), "application/pdf")}

    resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data={"title": "Corrupt Doc"},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    data = resp.json()
    assert "error" in data
    assert data["error"]["code"] == "DOCUMENT_PROCESSING_FAILED"
    assert "Malformed or unreadable PDF" in data["error"]["message"]


def test_api_empty_pdf_returns_422_contract(client: TestClient, auth_headers: dict):
    """
    ACCEPTANCE TEST:
    Verifies that an empty (0 bytes) PDF returns HTTP 422 with DOCUMENT_PROCESSING_FAILED.
    """
    files = {"file": ("empty.pdf", io.BytesIO(b""), "application/pdf")}

    resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data={"title": "Empty Doc"},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    data = resp.json()
    assert "error" in data
    assert data["error"]["code"] == "DOCUMENT_PROCESSING_FAILED"
    assert "PDF document is empty" in data["error"]["message"]
