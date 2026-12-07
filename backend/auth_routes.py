"""Authentication without logging passwords, emails, or raw request payloads."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from database import get_db
from models import User
from schemas import UserCreate, TokenResponse
from auth import get_password_hash, verify_password, create_access_token
from logger import api_logger

router = APIRouter(prefix="/auth", tags=["Authentication"])

@router.post("/register", response_model=dict, status_code=201)
def register_user(user: UserCreate, db: Session = Depends(get_db)):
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
    api_logger.info("User registered: %s", new_user.id)
    return {"message": "User created successfully", "user_id": new_user.id}

@router.post("/login", response_model=TokenResponse)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(or_(User.email == form_data.username, User.username == form_data.username)).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        api_logger.warning("Authentication failed")
        raise HTTPException(status_code=401, detail="Incorrect credentials", headers={"WWW-Authenticate": "Bearer"})
    return {"access_token": create_access_token({"sub": user.email}), "token_type": "bearer"}
