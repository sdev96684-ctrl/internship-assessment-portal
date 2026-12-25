"""Standalone RQ worker entrypoint for processing portal background jobs."""

import logging
import sys

from redis import Redis
from rq import Queue, SimpleWorker, Worker

from app.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> None:
    """Start an RQ worker listening on the 'portal' queue."""
    settings = get_settings()
    conn = Redis.from_url(settings.redis_url)
    queue = Queue("portal", connection=conn)

    # Windows lacks os.fork(), so SimpleWorker runs jobs in-process safely.
    worker_cls = SimpleWorker if sys.platform == "win32" else Worker
    logger.info("Starting %s on queue 'portal' (%s)", worker_cls.__name__, settings.redis_url)
    worker = worker_cls([queue], connection=conn)
    worker.work()


if __name__ == "__main__":
    main()
