from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: str, workspace_id: str | None = None) -> User | None:
        query = self.db.query(User).filter(User.id == user_id)
        if workspace_id:
            query = query.filter(User.workspace_id == workspace_id)
        return query.first()

    def get_by_email(self, email: str) -> User | None:
        return self.db.query(User).filter(User.email == email.lower()).first()

    def list_by_workspace(self, workspace_id: str, skip: int = 0, limit: int = 100) -> list[User]:
        return (
            self.db.query(User)
            .filter(User.workspace_id == workspace_id)
            .offset(skip)
            .limit(limit)
            .all()
        )

    def count_by_workspace(self, workspace_id: str) -> int:
        return self.db.query(User).filter(User.workspace_id == workspace_id).count()

    def create(self, user: User) -> User:
        user.email = user.email.lower()
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def update(self, user: User) -> User:
        self.db.commit()
        self.db.refresh(user)
        return user

    def delete(self, user: User) -> None:
        self.db.delete(user)
        self.db.commit()
