import uuid

from fastapi import APIRouter, HTTPException, Response

from app import crud
from app.agent import runs
from app.api.deps import CurrentUser, SessionDep
from app.core.security import set_session_cookie
from app.models import ChatPublic, PrivateChatCreate, PrivateLogin, UserPublic

# Test-data endpoints, mounted only when ENVIRONMENT=local (see app/api/main.py).
# The e2e tests create their data through these instead of touching the DB.
router = APIRouter(prefix="/private", tags=["private"])


@router.post("/login")
async def login(
    session: SessionDep, response: Response, login_in: PrivateLogin
) -> UserPublic:
    """Sign in as a test user without Google: the user for this email
    (created if new) and the same `session` cookie the Google callback sets."""
    user = await crud.upsert_google_user(
        session=session,
        google_sub=f"private:{login_in.email}",
        email=login_in.email,
        full_name=login_in.full_name,
    )
    set_session_cookie(response, user.id)
    return UserPublic.model_validate(user)


@router.post("/chats")
async def create_chat(
    session: SessionDep, user: CurrentUser, chat_in: PrivateChatCreate
) -> ChatPublic:
    """Create a chat for the signed-in user, optionally with a given
    `updated_at` (to test ordering)."""
    chat = await crud.create_chat(session=session, chat_in=chat_in, owner_id=user.id)
    return ChatPublic.model_validate(chat)


@router.post("/chats/{chat_id}/run/interrupt", status_code=204)
async def interrupt_run(
    session: SessionDep, user: CurrentUser, chat_id: uuid.UUID
) -> None:
    """Cancel the chat's running reply the way shutdown does: it ends as
    interrupted, without a saved reply."""
    chat = await crud.get_chat(session=session, chat_id=chat_id, owner_id=user.id)
    if chat is None or chat.active_run_id is None:
        raise HTTPException(status_code=404, detail="No run in progress")
    if not runs.interrupt_run(chat.active_run_id):
        raise HTTPException(status_code=404, detail="Run not in this process")
