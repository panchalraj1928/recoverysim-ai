import uuid


def generate_prefixed_id(prefix: str) -> str:
    """Generates a URL-safe prefixed UUID identifier (e.g. 'ws_4f9a12c8b7e1')."""
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def generate_workspace_id() -> str:
    return generate_prefixed_id("ws")


def generate_user_id() -> str:
    return generate_prefixed_id("usr")


def generate_project_id() -> str:
    return generate_prefixed_id("prj")


def generate_service_id() -> str:
    return generate_prefixed_id("svc")


def generate_document_id() -> str:
    return generate_prefixed_id("doc")


def generate_chunk_id() -> str:
    return generate_prefixed_id("chk")


def generate_runbook_id() -> str:
    return generate_prefixed_id("rbk")


def generate_simulation_id() -> str:
    return generate_prefixed_id("sim")


def generate_incident_id() -> str:
    return generate_prefixed_id("inc")


def generate_recovery_id() -> str:
    return generate_prefixed_id("rec")


def generate_evaluation_id() -> str:
    return generate_prefixed_id("eval")


def generate_audit_id() -> str:
    return generate_prefixed_id("aud")
