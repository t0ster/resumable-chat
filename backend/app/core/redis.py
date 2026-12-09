import uuid

from redis import Redis

from app.core.config import settings

redis_client: Redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)


def run_alive_key(run_id: uuid.UUID) -> str:
    """Heartbeat key: exists while the run's worker is alive."""
    return f"run:{run_id}:alive"


def run_events_key(run_id: uuid.UUID) -> str:
    """Redis Stream holding the run's UI stream events."""
    return f"run:{run_id}:events"


def run_cancel_key(run_id: uuid.UUID) -> str:
    """Set to ask the worker to stop."""
    return f"run:{run_id}:cancel"
