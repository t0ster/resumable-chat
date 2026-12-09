import logging

from sqlmodel import Session, select

from app.core.db import engine, init_db
from app.models import Chat

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main() -> None:
    logger.info("Creating initial data")
    with Session(engine) as session:
        init_db(session)
        chat = session.exec(select(Chat)).first()
        if chat:
            logger.info("Demo chat id: %s", chat.id)
    logger.info("Initial data created")


if __name__ == "__main__":
    main()
