import hashlib


def compute_sha256(content: str | bytes) -> str:
    """Computes a hexadecimal SHA-256 digest for given string or byte sequence."""
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def compute_chunk_hash(document_id: str, chunk_index: int, text: str) -> str:
    """Generates a deterministic hash for deduplicating chunks."""
    payload = f"{document_id}:{chunk_index}:{text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
