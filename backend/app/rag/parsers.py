import io
import json

from app.core.exceptions import DocumentProcessingError
from app.core.logging import logger


class DocumentParser:
    """Extracts raw text strings from diverse file formats (txt, md, json, yaml, pdf)."""

    @staticmethod
    def parse_text(raw_bytes: bytes, file_type: str) -> str:
        normalized_ext = file_type.lower().strip()

        if normalized_ext == ".pdf":
            return DocumentParser._parse_pdf(raw_bytes)

        try:
            text = raw_bytes.decode("utf-8", errors="replace")
        except Exception as exc:
            logger.warning("Failed to decode document bytes: %s", type(exc).__name__)
            raise DocumentProcessingError("Failed to decode document bytes.") from exc

        if normalized_ext == ".json":
            try:
                obj = json.loads(text)
                return json.dumps(obj, indent=2)
            except Exception:
                return text

        return text.strip()

    @staticmethod
    def _parse_pdf(raw_bytes: bytes) -> str:
        if not raw_bytes:
            raise DocumentProcessingError("PDF document is empty (0 bytes).")

        try:
            import pypdf
        except ImportError:  # pragma: no cover
            raise DocumentProcessingError("PDF processing library 'pypdf' is not installed.")

        try:
            reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
        except Exception as exc:
            logger.warning("Failed to parse PDF document header/structure: %s", type(exc).__name__)
            raise DocumentProcessingError("Malformed or unreadable PDF document.") from exc

        if reader.is_encrypted:
            # Attempt decryption with empty password for permission-only encrypted PDFs
            is_decrypted = False
            try:
                res = reader.decrypt("")
                is_decrypted = bool(res)
            except Exception:
                is_decrypted = False

            if reader.is_encrypted and not is_decrypted:
                raise DocumentProcessingError(
                    "Cannot extract text: PDF document is password-protected or encrypted."
                )

        if len(reader.pages) == 0:
            raise DocumentProcessingError("PDF document contains no pages.")

        page_texts: list[str] = []
        for idx, page in enumerate(reader.pages):
            try:
                page_text = page.extract_text()
                if page_text and page_text.strip():
                    page_texts.append(page_text.strip())
            except Exception as exc:
                logger.warning(
                    "Failed to extract text from PDF page %d: %s",
                    idx + 1,
                    type(exc).__name__,
                )
                raise DocumentProcessingError(
                    f"Failed to extract text from PDF page {idx + 1}."
                ) from exc

        full_text = "\n\n".join(page_texts).strip()
        if not full_text:
            raise DocumentProcessingError(
                "PDF document contains no extractable text (it may be scanned, image-only, or blank)."
            )

        return full_text
