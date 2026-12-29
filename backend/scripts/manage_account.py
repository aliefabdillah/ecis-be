"""Create or reset a local ECIS account using the database owner connection."""

import argparse
import getpass

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import LOCAL_ISSUER, hash_password
from app.db.session import session_factory
from app.models.entities import AuditLog, User


def read_password_hash() -> str:
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match")
    try:
        return hash_password(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def main():
    parser = argparse.ArgumentParser(description="Manage a local ECIS account")
    parser.add_argument("--username", required=True)
    parser.add_argument("--platform-admin", action="store_true")
    parser.add_argument("--platform-superadmin", action="store_true")
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()
    if args.platform_admin and args.platform_superadmin:
        raise SystemExit("Choose only one of --platform-admin or --platform-superadmin")
    username = args.username.strip()
    if not username or len(username) > 255:
        raise SystemExit("Username must be 1-255 characters")
    password_hash = read_password_hash()
    sessions = session_factory(get_settings())
    with sessions.begin() as session:
        existing = session.scalar(
            select(User).where(User.issuer == LOCAL_ISSUER, User.subject == username)
        )
        if args.reset_password:
            if existing is None:
                raise SystemExit("Local account not found")
            existing.password_hash = password_hash
            user = existing
            action = "account.password_reset"
            reason = "Manual local password reset"
        else:
            if existing is not None:
                raise SystemExit("Account already exists; use --reset-password")
            user = User(
                issuer=LOCAL_ISSUER,
                subject=username,
                password_hash=password_hash,
                is_platform_admin=args.platform_admin,
                is_platform_superadmin=args.platform_superadmin,
            )
            session.add(user)
            session.flush()
            action = "account.create"
            reason = "Manual local account provisioning"
        session.add(
            AuditLog(
                actor_id=user.id,
                company_id=None,
                action=action,
                entity="users",
                entity_id=user.id,
                request_id="operator-manage-account",
                change_metadata={"reason": reason},
            )
        )
    sessions.kw["bind"].dispose()
    state = "password reset" if args.reset_password else "created"
    print(f"Local account {username} {state}. Company access still requires membership.")


if __name__ == "__main__":
    main()
