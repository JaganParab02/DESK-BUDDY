"""Create a user from a trusted local terminal without opening registration."""
import getpass
import sys

from fastapi import HTTPException
from pydantic import ValidationError

from auth_routes import create_user
from database import SessionLocal
from schemas import UserCreate


def main():
    if not sys.stdin.isatty():
        raise SystemExit("A local interactive terminal is required")
    try:
        user = UserCreate(username=input("Username: "), email=input("Email: "),
                          password=getpass.getpass("Password: "))
        with SessionLocal() as db:
            create_user(user, db)
    except ValidationError:
        raise SystemExit("Invalid registration details") from None
    except HTTPException:
        raise SystemExit("Username or email already registered") from None
    except Exception:
        raise SystemExit("Could not create user. Check database configuration and migrations.") from None
    print("User created")


if __name__ == "__main__":
    main()
