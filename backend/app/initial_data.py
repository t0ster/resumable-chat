import asyncio
import logging

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.db import engine, init_db
from app.models import Chat

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    logger.info("Creating initial data")
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await init_db(session)
        chat = (await session.exec(select(Chat))).first()
        if chat:
            logger.info("Demo chat id: %s", chat.id)
    await engine.dispose()
    logger.info("Initial data created")


if __name__ == "__main__":
    asyncio.run(main())
