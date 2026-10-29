import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Force testing configuration
os.environ["ENVIRONMENT"] = "testing"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-minimum-32-characters-length!"
os.environ["SIMULATION_ENABLED"] = "true"
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_ANON_KEY"] = ""
os.environ["SUPABASE_JWT_SECRET"] = ""
os.environ["LLM_PROVIDER"] = "local"
os.environ["LLM_MODEL"] = "gpt-4o-mini"
os.environ["EMBEDDING_PROVIDER"] = "local"
os.environ["EMBEDDING_MODEL"] = "text-embedding-3-small"
os.environ["EMBEDDING_DIMENSIONS"] = "1536"

from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import User
from app.models.workspace import Workspace

# In-memory SQLite for fast, isolated tests
TEST_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=test_engine, expire_on_commit=False
)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db_session():
    connection = test_engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session: Session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def test_workspace(db_session: Session) -> Workspace:
    ws = Workspace(
        name="Test Workspace",
        slug="test-workspace",
        description="Isolated testing workspace",
    )
    db_session.add(ws)
    db_session.commit()
    db_session.refresh(ws)
    return ws


@pytest.fixture
def test_user(db_session: Session, test_workspace: Workspace) -> User:
    user = User(
        workspace_id=test_workspace.id,
        email="engineer@test.com",
        hashed_password=hash_password("password123"),
        full_name="Test Engineer",
        role="engineer",
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_admin_user(db_session: Session, test_workspace: Workspace) -> User:
    admin = User(
        workspace_id=test_workspace.id,
        email="admin@test.com",
        hashed_password=hash_password("password123"),
        full_name="Test Admin",
        role="admin",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)
    return admin


@pytest.fixture
def auth_headers(test_user: User) -> dict:
    token = create_access_token(
        subject=test_user.id,
        workspace_id=test_user.workspace_id,
        role=test_user.role,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers(test_admin_user: User) -> dict:
    token = create_access_token(
        subject=test_admin_user.id,
        workspace_id=test_admin_user.workspace_id,
        role=test_admin_user.role,
    )
    return {"Authorization": f"Bearer {token}"}
