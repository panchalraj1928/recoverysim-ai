import io

import pypdf
import pytest
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.core.exceptions import DocumentProcessingError
from app.rag.parsers import DocumentParser


def generate_pdf_bytes(pages_text: list[str], password: str | None = None) -> bytes:
    """Helper to synthesize valid PDF binary streams for testing without external fixtures."""
    writer = pypdf.PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})

    for text in pages_text:
        page = writer.add_blank_page(width=300, height=300)
        page[NameObject("/Resources")] = resources
        if text:
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 50 250 Td ({text}) Tj ET".encode("latin1"))
            page[NameObject("/Contents")] = stream

    if password:
        writer.encrypt(password)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_parse_valid_single_page_pdf():
    pdf_bytes = generate_pdf_bytes(["Database Failover Operational Runbook"])
    extracted = DocumentParser.parse_text(pdf_bytes, ".pdf")
    assert "Database Failover Operational Runbook" in extracted


def test_parse_multi_page_pdf():
    pdf_bytes = generate_pdf_bytes(
        [
            "Phase 1: Detect outage and verify replica lag.",
            "Phase 2: Promote standby and update DNS endpoints.",
        ]
    )
    extracted = DocumentParser.parse_text(pdf_bytes, ".pdf")
    assert "Phase 1: Detect outage and verify replica lag." in extracted
    assert "Phase 2: Promote standby and update DNS endpoints." in extracted
    assert "\n\n" in extracted


def test_parse_malformed_pdf_rejected():
    with pytest.raises(DocumentProcessingError) as exc_info:
        DocumentParser.parse_text(b"corrupted non-pdf data", ".pdf")
    assert "Malformed or unreadable PDF document" in str(exc_info.value)


def test_parse_empty_bytes_pdf_rejected():
    with pytest.raises(DocumentProcessingError) as exc_info:
        DocumentParser.parse_text(b"", ".pdf")
    assert "PDF document is empty (0 bytes)" in str(exc_info.value)


def test_parse_blank_pdf_without_text_rejected():
    # PDF with a blank page containing zero extractable text characters
    blank_pdf = generate_pdf_bytes([""])
    with pytest.raises(DocumentProcessingError) as exc_info:
        DocumentParser.parse_text(blank_pdf, ".pdf")
    assert "contains no extractable text" in str(exc_info.value)


def test_parse_encrypted_pdf_rejected():
    encrypted_pdf = generate_pdf_bytes(["Top Secret Recovery Plans"], password="mypassword123")
    with pytest.raises(DocumentProcessingError) as exc_info:
        DocumentParser.parse_text(encrypted_pdf, ".pdf")
    assert "password-protected or encrypted" in str(exc_info.value)


def test_preserve_existing_text_formats():
    # Markdown
    md_content = b"# Emergency Procedure\n\n1. Stop service.\n2. Restart."
    assert (
        DocumentParser.parse_text(md_content, ".md")
        == "# Emergency Procedure\n\n1. Stop service.\n2. Restart."
    )

    # Plain text
    txt_content = b"Simple operational notes line 1\nLine 2"
    assert (
        DocumentParser.parse_text(txt_content, ".txt") == "Simple operational notes line 1\nLine 2"
    )

    # JSON formatted
    json_content = b'{"service": "auth", "status": "active"}'
    parsed_json = DocumentParser.parse_text(json_content, ".json")
    assert '"service": "auth"' in parsed_json

    # YAML
    yaml_content = b"service: database\nreplicas: 3"
    assert DocumentParser.parse_text(yaml_content, ".yaml") == "service: database\nreplicas: 3"
    assert DocumentParser.parse_text(yaml_content, ".yml") == "service: database\nreplicas: 3"


def test_parse_pdf_page_extraction_failure_sanitized(monkeypatch):
    from pypdf._page import PageObject

    def mock_extract_text(self, *args, **kwargs):
        raise RuntimeError("Internal pypdf decompress stream fault: /FlateDecode failed")

    monkeypatch.setattr(PageObject, "extract_text", mock_extract_text)
    valid_pdf = generate_pdf_bytes(["Test Content"])
    with pytest.raises(DocumentProcessingError) as exc_info:
        DocumentParser.parse_text(valid_pdf, ".pdf")

    assert str(exc_info.value) == "Failed to extract text from PDF page 1."
    assert "Internal pypdf decompress stream fault" not in str(exc_info.value)
