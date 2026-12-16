import utils.cuda_libpath  # noqa: F401  Linux production: fix the torch CUDA shared library path
import os
import sys

from celery import Celery

import config


BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Celery puts the working folder on sys.path only while it imports this module, so add
# the backend folder unconditionally: task code imports services/ and core/ lazily.
sys.path.insert(0, BACKEND_ROOT)


celery_app = Celery(
    "emview",
    broker=config.CELERY_BROKER_URL,
    backend=config.CELERY_RESULT_BACKEND,
    include=[
        "tasks.ingest_tasks",
        "tasks.sbfsem_tasks",
        "tasks.sbfsem_recon_tasks",
        "tasks.sbfsem_alignment_tasks",
        "tasks.ai_tasks",
        "tasks.stats_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone=config.CELERY_TIMEZONE,
    enable_utc=False,
    task_track_started=True,
    task_time_limit=config.CELERY_TASK_TIME_LIMIT,
    worker_prefetch_multiplier=config.CELERY_WORKER_PREFETCH_MULTIPLIER,
    broker_connection_retry_on_startup=True,
    worker_max_tasks_per_child=100,
    task_default_queue="default",
    task_routes={
        "tasks.ingest_tasks.*": {"queue": "ingest"},
        "tasks.sbfsem_tasks.*": {"queue": "ingest"},
        "tasks.sbfsem_recon_tasks.*": {"queue": "ingest"},
        "tasks.sbfsem_alignment_tasks.*": {"queue": "ingest"},
        "tasks.ai_tasks.*": {"queue": "ai"},
        "tasks.stats_tasks.*": {"queue": "stats"},
    },
)

# Make sure @shared_task and .delay() are always bound to this app's Redis broker
celery_app.set_default()
