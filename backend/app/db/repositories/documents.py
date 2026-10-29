from sqlalchemy.orm import Session

from app.models.document import Document


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, document_id: str, workspace_id: str) -> Document | None:
        return (
            self.db.query(Document)
            .filter(Document.id == document_id, Document.workspace_id == workspace_id)
            .first()
        )

    def get_by_checksum(self, checksum_sha256: str, workspace_id: str) -> Document | None:
        return (
            self.db.query(Document)
            .filter(
                Document.checksum_sha256 == checksum_sha256, Document.workspace_id == workspace_id
            )
            .first()
        )

    def list_by_workspace(
        self, workspace_id: str, skip: int = 0, limit: int = 100
    ) -> list[Document]:
        return (
            self.db.query(Document)
            .filter(Document.workspace_id == workspace_id)
            .order_by(Document.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    def count_by_workspace(self, workspace_id: str) -> int:
        return self.db.query(Document).filter(Document.workspace_id == workspace_id).count()

    def create(self, document: Document) -> Document:
        self.db.add(document)
        self.db.commit()
        self.db.refresh(document)
        return document

    def update(self, document: Document) -> Document:
        self.db.commit()
        self.db.refresh(document)
        return document

    def delete(self, document: Document) -> None:
        self.db.delete(document)
        self.db.commit()
