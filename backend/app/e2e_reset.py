"""Drop and recreate the e2e database and flush its Redis DB.

Run before each local e2e run (Playwright starts it with the e2e backend);
then scripts/prestart.sh creates the tables. Refuses any database whose name
doesn't end in `_e2e`, so a wrong env var can't wipe the dev database.
"""

import asyncio
import logging

from psycopg import AsyncConnection, sql
from redis.asyncio import Redis

from app.core.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    db = settings.POSTGRES_DB
    if not db.endswith("_e2e"):
        raise SystemExit(f"Refusing to reset {db!r}: name must end in '_e2e'")

    maintenance_uri = settings.PSYCOPG_URI.rsplit("/", 1)[0] + "/postgres"
    async with await AsyncConnection.connect(maintenance_uri, autocommit=True) as conn:
        name = sql.Identifier(db)
        await conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name)
        )
        await conn.execute(sql.SQL("CREATE DATABASE {}").format(name))
    logger.info("Recreated database %s", db)

    redis = Redis.from_url(settings.REDIS_URL)
    await redis.flushdb()
    await redis.aclose()
    logger.info("Flushed Redis %s", settings.REDIS_URL)


if __name__ == "__main__":
    asyncio.run(main())
