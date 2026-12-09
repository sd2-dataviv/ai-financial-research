from celery import Celery

from app.config import get_settings

settings = get_settings()

celery = Celery("asi", broker=settings.redis_url, backend=settings.redis_url, include=["app.worker.tasks"])
celery.conf.update(
    timezone=settings.timezone,
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue="data",
    task_routes={
        "app.worker.tasks.research_write": {"queue": "llm"},
        "app.worker.tasks.classify_news": {"queue": "llm"},
        "app.worker.tasks.daily_intelligence": {"queue": "llm"},
        "app.worker.tasks.research_render": {"queue": "render"},
    },
    beat_schedule={
        # The tick reads schedule settings from the DB and starts whatever stage is due.
        "monitoring-tick": {"task": "app.worker.tasks.tick", "schedule": 60.0},
    },
    result_expires=24 * 3600,
)
