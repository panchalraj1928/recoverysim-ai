from app.utils.file_validation import sanitize_filename, validate_file_extension, validate_file_size


class DocumentLoader:
    """Safely reads raw bytes from uploads or file paths and checks safety constraints."""

    @staticmethod
    def load_bytes(raw_bytes: bytes, filename: str) -> tuple[bytes, str, str]:
        clean_name = sanitize_filename(filename)
        ext = validate_file_extension(clean_name)
        validate_file_size(len(raw_bytes))
        return raw_bytes, clean_name, ext
