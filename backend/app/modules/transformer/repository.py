"""Database access for transformers."""


from sqlalchemy.orm import Session

from app.modules.transformer.models import Transformer


class TransformerRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_all(self) -> list[Transformer]:
        return self.db.query(Transformer).all()

    def get(self, identifier: str) -> Transformer | None:
        return (
            self.db.query(Transformer)
            .filter(
                (Transformer.id == identifier)
                | (Transformer.transformer_code == identifier)
            )
            .first()
        )

    def get_first(self) -> Transformer | None:
        return self.db.query(Transformer).first()

    def get_or_first(self, identifier: str | None) -> Transformer | None:
        tx = self.get(identifier) if identifier else None
        return tx or self.get_first()

    def create(self, transformer: Transformer) -> Transformer:
        self.db.add(transformer)
        self.db.commit()
        self.db.refresh(transformer)
        return transformer

    def update(self, transformer: Transformer) -> Transformer:
        self.db.commit()
        self.db.refresh(transformer)
        return transformer

    def delete(self, transformer: Transformer) -> None:
        self.db.delete(transformer)
        self.db.commit()
