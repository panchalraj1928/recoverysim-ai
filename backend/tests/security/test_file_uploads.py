import io
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from app.core.config import settings
from app.core.exceptions import PayloadTooLargeError
from app.utils.file_validation import (
    read_bounded_file,
    validate_file_size,
)


def test_file_upload_rejects_unauthorized_extension(client: TestClient, auth_headers: dict):
    # Upload forbidden executable file
    files = {"file": ("malicious.exe", io.BytesIO(b"binary"), "application/octet-stream")}
    data = {"title": "Malicious Upload"}

    resp = client.post("/api/v1/documents/upload", files=files, data=data, headers=auth_headers)
    assert resp.status_code == 422
    assert "not permitted" in resp.text


def test_file_upload_sanitizes_path_traversal(client: TestClient, auth_headers: dict):
    files = {"file": ("../../etc/passwd.md", io.BytesIO(b"# Safe text"), "text/markdown")}
    data = {"title": "Path Traversal Test"}

    resp = client.post("/api/v1/documents/upload", files=files, data=data, headers=auth_headers)
    assert resp.status_code == 201
    doc = resp.json()
    assert "/" not in doc["filename"]
    assert ".." not in doc["filename"]


def test_unauthorized_extension_rejected_before_reading_body(
    client: TestClient, auth_headers: dict
):
    """Verifies that unauthorized file extensions are rejected before reading any body bytes."""
    data = {"title": "Fast Reject"}
    files = {"file": ("malicious.exe", io.BytesIO(b"payload" * 1000), "application/octet-stream")}

    with patch("app.api.v1.endpoints.documents.read_bounded_file") as mock_read:
        resp = client.post("/api/v1/documents/upload", files=files, data=data, headers=auth_headers)
        assert resp.status_code == 422
        assert "not permitted" in resp.text
        # Assert body reader was never invoked
        mock_read.assert_not_called()


def test_file_upload_rejects_oversized_file_http_413(client: TestClient, auth_headers: dict):
    """Verifies that an oversized file is rejected with HTTP 413 Payload Too Large."""
    # 25 MB limit + 1 KB excess
    oversized_bytes = b"A" * (25 * 1024 * 1024 + 1024)
    files = {"file": ("large_runbook.md", io.BytesIO(oversized_bytes), "text/markdown")}
    data = {"title": "Oversized Runbook"}

    resp = client.post("/api/v1/documents/upload", files=files, data=data, headers=auth_headers)
    assert resp.status_code == 413
    body = resp.json()
    assert body["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert "exceeds maximum allowed limit" in body["error"]["message"]
    assert body["error"]["details"]["max_mb"] == 25


def test_file_upload_exact_boundary_conditions(client: TestClient, auth_headers: dict, monkeypatch):
    """Tests exact boundary condition: limit bytes passes, limit + 1 byte fails with 413."""
    # Use 1 MB limit to test exact byte boundary efficiently
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    limit_bytes = 1 * 1024 * 1024

    # 1. Exact limit: exactly 1 MB
    exact_data = b"# Header\n" + b"X" * (limit_bytes - 9)
    assert len(exact_data) == limit_bytes
    files_exact = {"file": ("exact.md", io.BytesIO(exact_data), "text/markdown")}
    resp_exact = client.post(
        "/api/v1/documents/upload",
        files=files_exact,
        data={"title": "Exact Boundary Runbook"},
        headers=auth_headers,
    )
    assert resp_exact.status_code == 201
    doc_id = resp_exact.json()["id"]
    # Clean up created document
    client.delete(f"/api/v1/documents/{doc_id}", headers=auth_headers)

    # 2. Limit + 1 byte: 1 MB + 1 byte
    over_data = exact_data + b"Y"
    assert len(over_data) == limit_bytes + 1
    files_over = {"file": ("over.md", io.BytesIO(over_data), "text/markdown")}
    resp_over = client.post(
        "/api/v1/documents/upload",
        files=files_over,
        data={"title": "Over Boundary Runbook"},
        headers=auth_headers,
    )
    assert resp_over.status_code == 413
    assert resp_over.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_read_bounded_file_stops_reading_as_soon_as_limit_exceeded():
    """Verifies that reading stops immediately and does not consume the entire stream when limit is exceeded."""
    total_stream_size = 10 * 1024 * 1024  # 10 MB total
    limit_size = 100 * 1024  # 100 KB limit
    chunk_size = 32 * 1024  # 32 KB chunks

    bytes_read = 0

    class TrackingBytesIO(io.BytesIO):
        def read(self, size=-1):
            nonlocal bytes_read
            chunk = super().read(size)
            bytes_read += len(chunk)
            return chunk

    raw_stream = TrackingBytesIO(b"Z" * total_stream_size)
    upload_file = UploadFile(file=raw_stream, filename="stream.txt", size=None)

    with pytest.raises(PayloadTooLargeError) as exc_info:
        await read_bounded_file(upload_file, max_bytes=limit_size, chunk_size=chunk_size)

    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "PAYLOAD_TOO_LARGE"
    # The reader must have stopped immediately once limit was exceeded,
    # reading at most limit_size + 1 byte, NOT the full 10 MB!
    assert bytes_read <= limit_size + 1
    assert bytes_read < total_stream_size


def test_validate_file_size_helper():
    """Unit test for validate_file_size helper."""
    # Under limit passes
    validate_file_size(1024, max_mb=1)

    # Exact limit passes
    validate_file_size(1 * 1024 * 1024, max_mb=1)

    # 1 byte over limit raises PayloadTooLargeError
    with pytest.raises(PayloadTooLargeError) as exc_info:
        validate_file_size(1 * 1024 * 1024 + 1, max_mb=1)
    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_read_bounded_file_early_rejection_closes_upload_file():
    """
    Verifies that when file.size is known upfront and exceeds the limit:
    1. The upload is explicitly closed before PayloadTooLargeError is raised.
    2. PayloadTooLargeError is raised with HTTP status 413 and PAYLOAD_TOO_LARGE code.
    3. A failure during close does not hide the intended HTTP 413 PayloadTooLargeError.
    """
    limit_size = 100 * 1024  # 100 KB
    oversized = 150 * 1024  # 150 KB

    # 1. Normal early rejection with known file.size: verify file is closed
    raw_stream = io.BytesIO(b"M" * oversized)
    upload_file = UploadFile(file=raw_stream, filename="early_reject.txt", size=oversized)

    with pytest.raises(PayloadTooLargeError) as exc_info:
        await read_bounded_file(upload_file, max_bytes=limit_size)

    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "PAYLOAD_TOO_LARGE"
    assert exc_info.value.details["size_bytes"] == oversized
    assert upload_file.file.closed

    # 2. Cleanup failure during early rejection does not hide PayloadTooLargeError
    class BrokenCloseFile(io.BytesIO):
        def close(self):
            raise OSError("Disk flush error on close")

    broken_stream = BrokenCloseFile(b"N" * oversized)
    broken_upload_file = UploadFile(file=broken_stream, filename="broken_close.txt", size=oversized)

    with pytest.raises(PayloadTooLargeError) as exc_info2:
        await read_bounded_file(broken_upload_file, max_bytes=limit_size)

    assert exc_info2.value.status_code == 413
    assert exc_info2.value.code == "PAYLOAD_TOO_LARGE"
