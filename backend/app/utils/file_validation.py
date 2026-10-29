import os

from fastapi import UploadFile

from app.core.config import settings
from app.core.exceptions import PayloadTooLargeError, ValidationFailedError
from app.core.logging import logger


def validate_file_extension(filename: str, allowed_extensions: list[str] | None = None) -> str:
    """
    Validates that the file has an allowed extension and returns the normalized extension.
    Rejects files without extension or with unauthorized extensions.
    """
    if not filename or "." not in filename:
        raise ValidationFailedError("Uploaded file must have a valid extension.")

    _, ext = os.path.splitext(filename)
    normalized_ext = ext.lower()
    allowed = allowed_extensions or settings.ALLOWED_FILE_EXTENSIONS

    if normalized_ext not in allowed:
        raise ValidationFailedError(
            f"File extension '{normalized_ext}' is not permitted. Allowed: {allowed}"
        )
    return normalized_ext


def validate_file_size(size_bytes: int, max_mb: int | None = None) -> None:
    """Ensures file size does not exceed the configured maximum threshold."""
    limit_mb = max_mb or settings.MAX_UPLOAD_SIZE_MB
    max_bytes = limit_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise PayloadTooLargeError(
            f"File size ({size_bytes / (1024 * 1024):.2f} MB) exceeds maximum allowed limit of {limit_mb} MB.",
            details={"size_bytes": size_bytes, "max_bytes": max_bytes, "max_mb": limit_mb},
        )


async def read_bounded_file(
    file: UploadFile,
    max_bytes: int | None = None,
    chunk_size: int = 1024 * 1024,
) -> bytes:
    """
    Reads an UploadFile in bounded chunks up to max_bytes.
    Enforces file size limits during streaming to prevent unbounded memory consumption.
    Aborts immediately and frees buffered chunks as soon as the limit is exceeded.
    """
    limit = max_bytes if max_bytes is not None else settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    limit_mb = limit / (1024 * 1024)

    # Fast rejection if declared or known file size already exceeds limit
    if file.size is not None and file.size > limit:
        try:
            await file.close()
        except Exception as cleanup_err:
            logger.warning(f"Failed to close file during early size rejection: {cleanup_err}")
        raise PayloadTooLargeError(
            f"File size ({file.size / (1024 * 1024):.2f} MB) exceeds maximum allowed limit of {limit_mb:.2f} MB.",
            details={"size_bytes": file.size, "max_bytes": limit, "max_mb": limit_mb},
        )

    chunks: list[bytes] = []
    total_bytes = 0

    try:
        while True:
            # Request at most chunk_size bytes, bounded to limit - total_bytes + 1
            # so the very first byte exceeding limit is caught immediately
            to_read = min(chunk_size, (limit - total_bytes) + 1)
            chunk = await file.read(to_read)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > limit:
                chunks.clear()
                raise PayloadTooLargeError(
                    f"File size exceeds maximum allowed limit of {limit_mb:.2f} MB.",
                    details={"size_bytes": total_bytes, "max_bytes": limit, "max_mb": limit_mb},
                )
            chunks.append(chunk)

        content = b"".join(chunks)
        chunks.clear()
        return content
    except Exception:
        chunks.clear()
        try:
            await file.close()
        except Exception as cleanup_err:
            logger.warning(f"Failed to close file during upload failure cleanup: {cleanup_err}")
        raise


def sanitize_filename(filename: str) -> str:
    """Strips directory traversal sequences and unsafe characters from filenames."""
    base = os.path.basename(filename)
    safe_chars = [c for c in base if c.isalnum() or c in ("-", "_", ".", " ")]
    cleaned = "".join(safe_chars).strip()
    return cleaned if cleaned else "document"
