from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.service import Service
from app.models.workspace import Workspace


def test_database_model_relationships(db_session: Session):
    ws = Workspace(name="DB Test Workspace", slug="db-test-ws")
    db_session.add(ws)
    db_session.commit()

    prj = Project(workspace_id=ws.id, name="Banking App", slug="banking", environment="staging")
    db_session.add(prj)
    db_session.commit()

    svc = Service(
        workspace_id=ws.id,
        project_id=prj.id,
        name="Auth Service",
        service_type="api",
        criticality="tier_1",
    )
    db_session.add(svc)
    db_session.commit()

    # Query back
    fetched_ws = db_session.query(Workspace).filter(Workspace.id == ws.id).first()
    assert fetched_ws is not None
    assert len(fetched_ws.projects) == 1
    assert fetched_ws.projects[0].name == "Banking App"
    assert len(fetched_ws.projects[0].services) == 1
    assert fetched_ws.projects[0].services[0].name == "Auth Service"
    assert len(fetched_ws.services) == 1
    assert fetched_ws.services[0].name == "Auth Service"
