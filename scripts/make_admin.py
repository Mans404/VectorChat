"""Make one existing user an admin, without touching the database by hand.

    python scripts/make_admin.py --email you@example.com

The account has to exist first: register it through POST /api/v1/auth/register, then run this once.
The admin flag is read from the database on every request, so it works immediately, no re-login needed.
Take the flag away again with --revoke.
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from helpers.config import get_settings  # noqa: E402


def database_url() -> str:
    s = get_settings()
    return (f"postgresql+asyncpg://{s.POSTGRES_USERNAME}:{s.POSTGRES_PASSWORD}"
            f"@{s.POSTGRES_HOST}:{s.POSTGRES_PORT}/{s.POSTGRES_MAIN_DB}")


async def set_admin(email: str, is_admin: bool) -> int:
    engine = create_async_engine(database_url())
    try:
        async with engine.begin() as connection:
            found = await connection.execute(
                text("SELECT user_id, user_email FROM users WHERE lower(user_email) = lower(:email)"),
                {"email": email},
            )
            row = found.first()
            if row is None:
                print(f"no user with email {email}")
                print("register it first: POST /api/v1/auth/register {\"email\": ..., \"password\": ...}")
                return 1

            user_id, stored_email = row[0], row[1]
            await connection.execute(
                text("UPDATE users SET is_admin = :flag WHERE user_id = :user_id"),
                {"flag": is_admin, "user_id": user_id},
            )
    finally:
        await engine.dispose()

    state = "an admin" if is_admin else "no longer an admin"
    print(f"user {user_id} ({stored_email}) is {state}")
    if is_admin:
        print("log in with this account, then use GET /api/v1/admin/users")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Set or clear the admin flag on one user.")
    parser.add_argument("--email", required=True, help="the user's email, as registered")
    parser.add_argument("--revoke", action="store_true", help="clear the flag instead of setting it")
    args = parser.parse_args()
    return asyncio.run(set_admin(email=args.email, is_admin=not args.revoke))


if __name__ == "__main__":
    sys.exit(main())
