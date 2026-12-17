import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from app import crud
from app.api.deps import SessionDep
from app.core import oauth
from app.core.security import set_session_cookie

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/oauth/google", tags=["oauth"])


def _error_redirect(error: str) -> RedirectResponse:
    return RedirectResponse(f"/?error={error}", status_code=302)


@router.get("/login", responses={302: {}, 503: {"description": "Not configured"}})
async def google_login(request: Request) -> Response:
    """Start Google sign-in: redirect to Google's consent screen."""
    if not oauth.google_configured():
        raise HTTPException(status_code=503, detail="Google sign-in not configured")
    try:
        return await oauth.authorize_redirect(request)
    except oauth.SignInError as e:
        logger.warning("Google sign-in unavailable: %s", e)
        return _error_redirect("google_sign_in_failed")


@router.get("/callback", response_class=RedirectResponse, status_code=302)
async def google_callback(request: Request, session: SessionDep) -> Response:
    """Google redirects here. Signs the user in (creating them on first
    sign-in) with a `session` cookie, then redirects to `/`; on failure
    redirects to `/?error=...`. No token is ever put in the URL."""
    try:
        info = await oauth.fetch_user_info(request)
    except oauth.SignInError as e:
        logger.info("Google sign-in failed: %s", e)
        return _error_redirect("google_sign_in_failed")
    if not info.email_verified:
        return _error_redirect("email_not_verified")
    user = await crud.upsert_google_user(
        session=session,
        google_sub=info.sub,
        email=info.email,
        full_name=info.name,
    )
    response = RedirectResponse("/", status_code=302)
    set_session_cookie(response, user.id)
    return response
