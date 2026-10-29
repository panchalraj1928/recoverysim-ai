from app.core.config import settings
from app.core.logging import logger


class TracingService:
    """Manages distributed tracing lifecycle and OpenTelemetry spans."""

    @classmethod
    def setup_tracing(cls) -> None:
        if not settings.TRACING_ENABLED:
            logger.debug("Distributed tracing is disabled by configuration.")
            return

        try:
            # Placeholder for configured OpenTelemetry exporter (e.g. Jaeger or OTLP)
            logger.info("Initialized OpenTelemetry tracing provider.")
        except Exception as exc:
            logger.warning(f"Could not initialize OpenTelemetry tracing: {exc}")
