from app.workers.celery_app import celery_app


@celery_app.task(name="tasks.ping")
def ping_task() -> str:
    """Diagnostic health ping task."""
    return "pong"
