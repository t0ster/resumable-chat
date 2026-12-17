from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud


async def test_upsert_google_user_creates_then_refreshes(db: AsyncSession) -> None:
    user = await crud.upsert_google_user(
        session=db, google_sub="g-1", email="a@example.com", full_name="A"
    )
    again = await crud.upsert_google_user(
        session=db, google_sub="g-1", email="b@example.com", full_name=None
    )

    assert again.id == user.id
    assert (again.email, again.full_name) == ("b@example.com", None)
    assert await crud.get_user(session=db, user_id=user.id) == again


async def test_upsert_google_user_keys_on_sub(db: AsyncSession) -> None:
    a = await crud.upsert_google_user(
        session=db, google_sub="g-1", email="same@example.com", full_name=None
    )
    b = await crud.upsert_google_user(
        session=db, google_sub="g-2", email="same@example.com", full_name=None
    )

    assert a.id != b.id
