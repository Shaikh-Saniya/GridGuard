
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.transformer.models import Transformer
from app.modules.transformer.repository import TransformerRepository
from app.modules.transformer.schemas import (
    TransformerCreate,
    TransformerResponse,
    TransformerUpdate,
)

router = APIRouter(prefix="/transformers", tags=["Transformers"])


@router.get("", response_model=list[TransformerResponse])
def get_transformers(db: Session = Depends(get_db)):
    return TransformerRepository(db).list_all()


@router.get("/{transformer_id}", response_model=TransformerResponse)
def get_transformer(transformer_id: str, db: Session = Depends(get_db)):
    tx = TransformerRepository(db).get(transformer_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Transformer not found")
    return tx


@router.post("", response_model=TransformerResponse)
def create_transformer(tx_in: TransformerCreate, db: Session = Depends(get_db)):
    repository = TransformerRepository(db)
    if repository.get(tx_in.transformer_code):
        raise HTTPException(status_code=400, detail="Transformer code already exists")
    return repository.create(Transformer(**tx_in.model_dump()))


@router.put("/{transformer_id}", response_model=TransformerResponse)
def update_transformer(
    transformer_id: str, tx_in: TransformerUpdate, db: Session = Depends(get_db)
):
    repository = TransformerRepository(db)
    tx = repository.get(transformer_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Transformer not found")
    for field, value in tx_in.model_dump(exclude_unset=True).items():
        setattr(tx, field, value)
    return repository.update(tx)
