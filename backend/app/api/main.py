from fastapi import APIRouter

from app.api.routes import auth, chats, oauth, private, utils
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(utils.router)
api_router.include_router(oauth.router)
api_router.include_router(auth.router)
api_router.include_router(chats.router)

if settings.ENVIRONMENT == "local":
    api_router.include_router(private.router)
