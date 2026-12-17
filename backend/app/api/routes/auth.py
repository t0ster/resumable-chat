from fastapi import APIRouter, Response

from app.core.security import delete_session_cookie

router = APIRouter(tags=["auth"])


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    """Sign out: clear the `session` cookie."""
    delete_session_cookie(response)
