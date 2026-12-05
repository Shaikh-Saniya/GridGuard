"""Authentication business logic."""


from fastapi import HTTPException

from app.core.security import create_access_token, get_password_hash, verify_password
from app.modules.auth.models import User
from app.modules.auth.repository import UserRepository


class AuthService:
    def __init__(self, repository: UserRepository):
        self.repository = repository

    def register(self, *, email: str, password: str, full_name: str, role: str) -> User:
        if self.repository.get_by_email(email):
            raise HTTPException(status_code=400, detail="User email already registered")
        return self.repository.create(
            email=email,
            hashed_password=get_password_hash(password),
            full_name=full_name,
            role=role,
        )

    def authenticate(self, *, email: str, password: str) -> User:
        user = self.repository.get_by_email(email)
        if not user or not verify_password(password, user.hashed_password):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return user

    def issue_token(self, user: User) -> str:
        return create_access_token(subject=user.id)

    def get_user(self, user_id: str) -> User | None:
        return self.repository.get(user_id)
