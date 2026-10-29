from sqlalchemy.orm import Session

from app.db.repositories.projects import ProjectRepository
from app.db.repositories.workspaces import WorkspaceRepository
from app.models.project import Project
from app.models.workspace import Workspace


def test_project_repository_scoping(db_session: Session):
    ws_repo = WorkspaceRepository(db_session)
    prj_repo = ProjectRepository(db_session)

    ws1 = ws_repo.create(Workspace(name="WS 1", slug="ws-1"))
    ws2 = ws_repo.create(Workspace(name="WS 2", slug="ws-2"))

    p1 = prj_repo.create(Project(workspace_id=ws1.id, name="Project Alpha", slug="alpha"))
    p2 = prj_repo.create(Project(workspace_id=ws2.id, name="Project Beta", slug="beta"))

    # ws1 should only see p1
    ws1_projects = prj_repo.list_by_workspace(ws1.id)
    assert len(ws1_projects) == 1
    assert ws1_projects[0].id == p1.id

    # ws2 should only see p2
    ws2_projects = prj_repo.list_by_workspace(ws2.id)
    assert len(ws2_projects) == 1
    assert ws2_projects[0].id == p2.id
