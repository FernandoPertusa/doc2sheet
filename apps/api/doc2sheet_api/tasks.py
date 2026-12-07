"""Dramatiq actor that processes one uploaded document, on the Redis broker.

Run: uv run dramatiq doc2sheet_api.tasks --processes 1 --threads 1

One process, one thread: the OCR model (PP-OCRv6 medium) is loaded once per process and uses all
the cores it is given, so parallel jobs would only compete for CPU and RAM. The model loads on the
first scan; native PDFs never pay for it. A failed document is marked `error` by `service.process`
itself, so the actor never retries.
"""

from __future__ import annotations

import uuid

import dramatiq
from doc2sheet_extraction.ocr import LazyOcr, PaddleWorker
from dramatiq.brokers.redis import RedisBroker

from doc2sheet_api import logsafe, service
from doc2sheet_api.db import Database
from doc2sheet_api.settings import from_env

settings = from_env()
dramatiq.set_broker(RedisBroker(url=settings.redis_url))  # type: ignore[no-untyped-call]
logsafe.install()

_db: Database | None = None
_ocr = LazyOcr(PaddleWorker.default)


def _database() -> Database:
    global _db
    if _db is None:
        _db = Database(settings.database_url)
        _db.create_all()
    return _db


@dramatiq.actor(queue_name="documents", max_retries=0, time_limit=15 * 60 * 1000)
def process_document(document_id: str) -> None:
    service.process(_database(), settings.data_dir, uuid.UUID(document_id), _ocr)
