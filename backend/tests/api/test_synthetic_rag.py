import io
import uuid

from fastapi.testclient import TestClient

SYNTHETIC_RUNBOOK_CONTENT = b"""# RecoverySim Production Disaster Recovery Runbook

## 1. Objectives & SLAs
The target Recovery Time Objective (RTO) for core database recovery is 4 hours.
The target Recovery Point Objective (RPO) is 30 minutes of data loss maximum.

## 2. Backup Schedules and Retention
Daily full database backups execute automatically at 01:30 IST.
Incremental backups run continuously every 30 minutes.
Retention policy:
- Daily backups are retained for 14 days.
- Weekly snapshot backups are retained for 8 weeks.

## 3. Incident Response and Escalation Procedures
For any Severity-1 (SEV-1) outage:
- An Incident Commander must be formally designated within 10 minutes.
- If primary node failover is unconfirmed after 15 minutes, escalation is triggered to the Engineering Manager.
- A Post-Incident Review (PIR) must be completed within 5 business days of incident resolution.
"""


def test_synthetic_runbook_rag_end_to_end(client: TestClient, auth_headers: dict):
    """
    Validates end-to-end synthetic runbook indexing, grounded RAG retrieval,
    source citations, and ungrounded rejection for unrelated queries.
    """
    doc_title = f"RecoverySim Operational Runbook {uuid.uuid4().hex[:6]}"
    files = {
        "file": ("synthetic_runbook.md", io.BytesIO(SYNTHETIC_RUNBOOK_CONTENT), "text/markdown")
    }
    data = {"title": doc_title}

    # 1. Upload & Index Document
    upload_resp = client.post(
        "/api/v1/documents/upload",
        files=files,
        data=data,
        headers=auth_headers,
    )
    assert upload_resp.status_code == 201
    doc_data = upload_resp.json()
    assert doc_data["title"] == doc_title
    assert doc_data["status"] == "indexed"
    assert doc_data["chunk_count"] > 0
    doc_id = doc_data["id"]

    try:
        # Verify indexed chunks contain all operational runbook facts
        detail_resp = client.get(f"/api/v1/documents/{doc_id}", headers=auth_headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["chunk_count"] > 0
        full_content = " ".join(c["content"] for c in detail["chunks"])
        assert "4 hours" in full_content
        assert "30 minutes" in full_content
        assert "01:30 IST" in full_content
        assert "14 days" in full_content
        assert "8 weeks" in full_content
        assert "10 minutes" in full_content
        assert "Engineering Manager" in full_content
        assert "5 business days" in full_content

        # 2. Query RTO / RPO
        q1_resp = client.post(
            "/api/v1/knowledge/query",
            json={"query": "What are the target RTO and RPO for disaster recovery?", "top_k": 3},
            headers=auth_headers,
        )
        assert q1_resp.status_code == 200
        q1_data = q1_resp.json()
        assert len(q1_data["citations"]) > 0
        assert any(c["document_id"] == doc_id for c in q1_data["citations"])
        assert any(
            "4 hours" in c["snippet"] or "30 minutes" in c["snippet"] for c in q1_data["citations"]
        )
        assert q1_data["grounded"] is True

        # 3. Query Backup Schedule & Retention
        q2_resp = client.post(
            "/api/v1/knowledge/query",
            json={"query": "What is the backup schedule and retention policy?", "top_k": 3},
            headers=auth_headers,
        )
        assert q2_resp.status_code == 200
        q2_data = q2_resp.json()
        assert len(q2_data["citations"]) > 0
        assert any(c["document_id"] == doc_id for c in q2_data["citations"])
        assert q2_data["grounded"] is True

        # 4. Query Escalation Timelines
        q3_resp = client.post(
            "/api/v1/knowledge/query",
            json={
                "query": "What is the incident commander designation time for SEV-1?",
                "top_k": 3,
            },
            headers=auth_headers,
        )
        assert q3_resp.status_code == 200
        q3_data = q3_resp.json()
        assert len(q3_data["citations"]) > 0
        assert any(c["document_id"] == doc_id for c in q3_data["citations"])
        assert q3_data["grounded"] is True

        # 5. Query with no matching document chunks must return missing_evidence=True and grounded=False
        unrelated_resp = client.post(
            "/api/v1/knowledge/query",
            json={
                "query": "What is the warp drive antimatter injector configuration?",
                "top_k": 3,
                "document_ids": ["doc_non_existent_9999"],
            },
            headers=auth_headers,
        )
        assert unrelated_resp.status_code == 200
        unrelated_data = unrelated_resp.json()
        assert unrelated_data["missing_evidence"] is True
        assert unrelated_data["grounded"] is False

    finally:
        # Clean up test document
        client.delete(f"/api/v1/documents/{doc_id}", headers=auth_headers)
