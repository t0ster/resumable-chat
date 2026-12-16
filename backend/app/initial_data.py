import asyncio
import logging

from app.core.db import engine, init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    logger.info("Creating checkpoint tables")
    await init_db()
    await engine.dispose()
    logger.info("Checkpoint tables created")


if __name__ == "__main__":
    asyncio.run(main())
