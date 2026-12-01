"""请求/响应模型。未知字段一律 422（extra=forbid），避免悄悄塞字段绕过校验。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import RelationSource, RelationType


class RelationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_a: uuid.UUID
    company_b: uuid.UUID
    relation_type: RelationType
    source: RelationSource = RelationSource.STAFF_MARKED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    valid_until: datetime | None = None
    note: str | None = Field(default=None, max_length=500)
    site_id: uuid.UUID | None = None


class RelationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    org_id: uuid.UUID
    site_id: uuid.UUID | None
    company_a: uuid.UUID
    company_b: uuid.UUID
    relation_type: RelationType
    source: RelationSource
    confidence: float
    valid_until: datetime | None
    note: str | None
    created_at: datetime
    created_by: uuid.UUID | None
    updated_at: datetime
    deleted_at: datetime | None

    @field_validator("confidence", mode="before")
    @classmethod
    def _decimal_to_float(cls, value: object) -> float:
        return float(value)  # type: ignore[arg-type]


class RelationDeleted(BaseModel):
    id: uuid.UUID
    deleted_at: datetime
    reason: str


class DealClosedEvent(BaseModel):
    """商机成交结项事件（由 S2-CRM / 商机模块投递）。"""

    model_config = ConfigDict(extra="forbid")

    deal_id: str = Field(min_length=1, max_length=128)
    org_id: uuid.UUID
    site_id: uuid.UUID | None = None
    company_a: uuid.UUID
    company_b: uuid.UUID
    actor_id: uuid.UUID | None = None
    occurred_at: datetime | None = None


class DealClosedResult(BaseModel):
    deal_id: str
    relation_id: uuid.UUID
    created: bool
    relation_type: RelationType = RelationType.COOPERATED
    source: RelationSource = RelationSource.DEAL_RECORD
