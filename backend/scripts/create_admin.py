#!/usr/bin/env python3
import os
import sys

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.security import hash_password
from app.db.init_db import init_db
from app.db.repositories.users import UserRepository
from app.db.repositories.workspaces import WorkspaceRepository
from app.db.session import SessionLocal
from app.models.user import User
from app.models.workspace import Workspace


def create_admin_user(email: str, password: str, workspace_slug: str = "default") -> None:
    init_db()
    with SessionLocal() as db:
        ws_repo = WorkspaceRepository(db)
        user_repo = UserRepository(db)

        ws = ws_repo.get_by_slug(workspace_slug)
        if not ws:
            ws = Workspace(name="Primary Workspace", slug=workspace_slug)
            ws = ws_repo.create(ws)

        existing = user_repo.get_by_email(email)
        if existing:
            print(f"User '{email}' already exists.")
            return

        user = User(
            workspace_id=ws.id,
            email=email,
            hashed_password=hash_password(password),
            full_name="System Administrator",
            role="admin",
            is_active=True,
            is_superuser=True,
        )
        user_repo.create(user)
        print(f"Successfully created admin user: {email} in workspace: {ws.slug}")


if __name__ == "__main__":
    email = sys.argv[1] if len(sys.argv) > 1 else "admin@recoverysim.ai"
    password = sys.argv[2] if len(sys.argv) > 2 else "admin123456"
    create_admin_user(email, password)
