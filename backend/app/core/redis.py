import uuid

from redis.asyncio import Redis

from app.core.config import settings

redis_client: Redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)


def run_alive_key(run_id: uuid.UUID) -> str:
    """Heartbeat key: exists while the run's worker is alive."""
    return f"run:{run_id}:alive"
