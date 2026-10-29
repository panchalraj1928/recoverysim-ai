"""
Integration tests for transaction boundaries, connection pooling, and RLS session context.

Clearly distinguishes:
- [Simulated PostgreSQL Environment]: Tests the after_begin hook behavior and PostgreSQL session context propagation across commit/rollback boundaries.
- [SQLite Local Environment]: Tests SQLite fallback where PostgreSQL-specific set_config is safely bypassed without syntax errors.
"""

from unittest.mock import MagicMock

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import set_rls_transaction_context


def test_transaction_boundary_user_context_lifecycle_postgresql_simulation():
    """
    [Simulated PostgreSQL Environment]
    Verifies that when connected to PostgreSQL, the after_begin event listener
    re-applies 'app.current_user_id' across multiple transaction boundaries
    (initial query, post-commit transaction, and post-rollback transaction)
    using transaction-local scoping (is_local=true).
    """
    executed_statements = []

    # Mock connection simulating PostgreSQL dialect
    mock_connection = MagicMock()
    mock_connection.dialect.name = "postgresql"

    def record_execute(stmt, params=None):
        executed_statements.append((str(stmt), params))

    mock_connection.execute.side_effect = record_execute

    # Simulated session with authenticated user context
    mock_session = MagicMock(spec=Session)
    mock_session.info = {"current_user_id": "usr_tenant_test_123"}

    # 1. First transaction begin
    mock_transaction_1 = MagicMock()
    set_rls_transaction_context(mock_session, mock_transaction_1, mock_connection)

    assert len(executed_statements) == 1
    assert "set_config('app.current_user_id', :uid, true)" in executed_statements[0][0]
    assert executed_statements[0][1] == {"uid": "usr_tenant_test_123"}

    # 2. Simulate transaction commit (which ends the transaction in PostgreSQL)
    # The subsequent query starts a new transaction, invoking after_begin again:
    mock_transaction_2 = MagicMock()
    set_rls_transaction_context(mock_session, mock_transaction_2, mock_connection)

    assert len(executed_statements) == 2
    assert executed_statements[1][1] == {"uid": "usr_tenant_test_123"}

    # 3. Simulate rollback and subsequent query
    mock_transaction_3 = MagicMock()
    set_rls_transaction_context(mock_session, mock_transaction_3, mock_connection)

    assert len(executed_statements) == 3
    assert executed_statements[2][1] == {"uid": "usr_tenant_test_123"}


def test_transaction_boundary_sqlite_fallback():
    """
    [SQLite Local Environment]
    Verifies that in local SQLite development and testing, the after_begin listener
    detects the SQLite dialect and safely skips PostgreSQL set_config commands,
    allowing seamless SQLite fallback without syntax errors.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    db = TestingSession()
    db.info["current_user_id"] = "usr_sqlite_user"

    # Query 1 (begins transaction)
    res1 = db.execute(text("SELECT 100")).scalar()
    assert res1 == 100

    # Commit ends transaction
    db.commit()

    # Query 2 (begins new transaction after commit)
    res2 = db.execute(text("SELECT 200")).scalar()
    assert res2 == 200

    # Rollback ends transaction
    db.rollback()

    # Query 3 (begins new transaction after rollback)
    res3 = db.execute(text("SELECT 300")).scalar()
    assert res3 == 300

    db.close()


def test_request_lifecycle_session_pool_isolation():
    """
    [Simulated Pool Lifecycle]
    Verifies that user context stored in session.info is confined strictly
    to that session instance and does not leak to subsequent sessions drawn
    from the connection pool.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    # Request 1: Authenticated User A
    session_req1 = TestingSession()
    session_req1.info["current_user_id"] = "user_tenant_A"
    session_req1.execute(text("SELECT 1"))
    session_req1.commit()
    session_req1.close()  # Returned to pool

    # Request 2: Unauthenticated or New User B
    session_req2 = TestingSession()
    # New session must NOT inherit User A's context from session_req1
    assert "current_user_id" not in session_req2.info
    session_req2.execute(text("SELECT 1"))
    session_req2.close()
