"""Authentication without logging passwords, emails, or raw request payloads."""
import logging
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from database import get_db
from models import User
from schemas import UserCreate, TokenResponse, StrictModel
from auth import get_password_hash, verify_password, create_access_token, pwd_context
from config import settings
from dependencies import get_current_user
from logger import event
from protection import check_limit

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegistrationPolicy(StrictModel):
    registration_open: bool


class Account(StrictModel):
    username: str


@router.get("/policy", response_model=RegistrationPolicy)
def registration_policy():
    return RegistrationPolicy(registration_open=settings.registration_open)


@router.get("/me", response_model=Account)
def my_account(user: User = Depends(get_current_user)):
    return Account(username=user.username)

@router.post("/register", response_model=dict, status_code=201)
def register_user(user: UserCreate, db: Session = Depends(get_db)):
    if not settings.registration_open:
        raise HTTPException(403, "Registration is closed")
    new_user = create_user(user, db)
    return {"message": "User created successfully", "user_id": new_user.id}


def create_user(user, db):
    if db.query(User).filter(or_(User.email == user.email, User.username == user.username)).first():
        raise HTTPException(status_code=409, detail="Username or email already registered")
    new_user = User(username=user.username, email=user.email, hashed_password=get_password_hash(user.password))
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email already registered") from exc
    db.refresh(new_user)
    event("user_registered", user_id=new_user.id)
    return new_user

@router.post("/login", response_model=TokenResponse)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(or_(User.email == form_data.username, User.username == form_data.username)).first()
    account = user.id if user is not None else sha256(form_data.username.casefold().encode()).hexdigest()
    check_limit("login_account", account, settings.auth_account_rate)
    if user is None:
        pwd_context.dummy_verify()
    if user is None or not verify_password(form_data.password, user.hashed_password):
        event("login_failed", level=logging.WARNING)
        raise HTTPException(status_code=401, detail="Incorrect credentials", headers={"WWW-Authenticate": "Bearer"})
    event("login_succeeded", user_id=user.id)
    return {"access_token": create_access_token(user.id, user.token_version), "token_type": "bearer"}


@router.post("/logout", status_code=204)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Compare-and-set ensures an overlapping logout cannot revoke newly issued credentials.
    changed = db.execute(update(User).where(User.id == user.id, User.token_version == user.token_version)
                         .values(token_version=uuid4().hex)).rowcount
    db.commit()
    if changed:
        event("user_tokens_revoked", user_id=user.id)
    return Response(status_code=204)
