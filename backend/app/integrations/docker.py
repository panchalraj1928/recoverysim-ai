from typing import Any


class DockerIntegration:
    """Isolated adapter inspecting container states or mock-orchestrating test sandbox containers."""

    @staticmethod
    def inspect_container_status(container_name: str) -> dict[str, Any]:
        # Sandboxed mock inspection avoiding raw socket exposures
        return {
            "container_name": container_name,
            "status": "running",
            "health": "healthy",
            "restart_count": 0,
        }
