import uuid

from redis.asyncio import Redis

from app.core.config import settings

redis_client: Redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)


def run_alive_key(run_id: uuid.UUID) -> str:
    """Heartbeat key: exists while the run's worker is alive."""
    return f"run:{run_id}:alive"


def run_key(run_id: uuid.UUID) -> str:
    """Hash: chat_id, assistant_message_id (once the first token arrives)."""
    return f"run:{run_id}"


def run_events_key(run_id: uuid.UUID) -> str:
    """Stream: the run's UI message stream, one SSE data payload per entry."""
    return f"run:{run_id}:events"


def run_cancel_key(run_id: uuid.UUID) -> str:
    """Set to ask the run's worker to stop."""
    return f"run:{run_id}:cancel"
