"""Email template CRUD endpoints."""

import logging
import re
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.domain import Domain
from mail_common.models.template import EmailTemplate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/templates", tags=["templates"])

VARIABLE_PATTERN = re.compile(r"\{\{\s*(\w+)\s*\}\}")


class TemplateCreate(BaseModel):
    domain_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    subject: str | None = None
    html_body: str | None = None
    text_body: str | None = None


class TemplateUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    subject: str | None = None
    html_body: str | None = None
    text_body: str | None = None
    is_active: bool | None = None


class TemplateResponse(BaseModel):
    id: uuid.UUID
    domain_id: uuid.UUID
    name: str
    description: str | None
    subject: str | None
    html_body: str | None
    text_body: str | None
    variables: list[str]
    version: int
    is_active: bool
    created_at: str
    updated_at: str
    model_config = {"from_attributes": True}


def _extract_variables(template: EmailTemplate) -> list[str]:
    """Extract {{ variable }} names from all template fields."""
    variables: set[str] = set()
    for field in (template.subject, template.html_body, template.text_body):
        if field:
            variables.update(VARIABLE_PATTERN.findall(field))
    return sorted(variables)


@router.get("", response_model=list[TemplateResponse])
async def list_templates(
    domain_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[EmailTemplate]:
    stmt = select(EmailTemplate)
    if domain_id:
        stmt = stmt.where(EmailTemplate.domain_id == domain_id)
    stmt = stmt.order_by(EmailTemplate.name)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(
    template_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> EmailTemplate:
    tmpl = await session.get(EmailTemplate, template_id)
    if tmpl is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return tmpl


@router.post("", response_model=TemplateResponse, status_code=201)
async def create_template(
    body: TemplateCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> EmailTemplate:
    domain = await session.get(Domain, body.domain_id)
    if domain is None:
        raise HTTPException(status_code=400, detail="Domain not found")

    # Check name uniqueness within domain
    existing = await session.execute(
        select(EmailTemplate).where(
            EmailTemplate.domain_id == body.domain_id,
            EmailTemplate.name == body.name,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Template name already exists for this domain")

    tmpl = EmailTemplate(
        domain_id=body.domain_id,
        name=body.name,
        description=body.description,
        subject=body.subject,
        html_body=body.html_body,
        text_body=body.text_body,
    )
    # Auto-extract variables
    tmpl.variables = _extract_variables(tmpl)
    session.add(tmpl)
    await session.flush()
    await session.refresh(tmpl)
    logger.info("Template created: %s (domain=%s)", tmpl.name, domain.name)
    return tmpl


@router.patch("/{template_id}", response_model=TemplateResponse)
async def update_template(
    template_id: uuid.UUID,
    body: TemplateUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> EmailTemplate:
    tmpl = await session.get(EmailTemplate, template_id)
    if tmpl is None:
        raise HTTPException(status_code=404, detail="Template not found")

    if body.name is not None:
        tmpl.name = body.name
    if body.description is not None:
        tmpl.description = body.description
    if body.subject is not None:
        tmpl.subject = body.subject
    if body.html_body is not None:
        tmpl.html_body = body.html_body
    if body.text_body is not None:
        tmpl.text_body = body.text_body
    if body.is_active is not None:
        tmpl.is_active = body.is_active

    tmpl.variables = _extract_variables(tmpl)
    tmpl.version += 1
    await session.flush()
    await session.refresh(tmpl)
    return tmpl


@router.delete("/{template_id}", status_code=204)
async def delete_template(
    template_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    tmpl = await session.get(EmailTemplate, template_id)
    if tmpl is None:
        raise HTTPException(status_code=404, detail="Template not found")
    await session.delete(tmpl)
    await session.flush()
    logger.info("Template deleted: %s", tmpl.name)
