from fastapi import APIRouter

from app import crud
from app.api.deps import SessionDep
from app.models import ChatPublic, PrivateChatCreate

# Test-data endpoints, mounted only when ENVIRONMENT=local (see app/api/main.py).
# The e2e tests create their data through these instead of touching the DB.
router = APIRouter(prefix="/private", tags=["private"])


@router.post("/chats")
async def create_chat(session: SessionDep, chat_in: PrivateChatCreate) -> ChatPublic:
    """Create a chat, optionally with a given `updated_at` (to test ordering)."""
    chat = await crud.create_chat(session=session, chat_in=chat_in)
    await session.commit()
    return ChatPublic.model_validate(chat)
