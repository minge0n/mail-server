"""HTTP Sending API — Mailgun-compatible REST endpoint for sending emails.

POST /api/v1/messages — Send a transactional email via HTTP API.
Supports: plain text, HTML, templates with variable substitution,
tags, scheduled sending, tracking options.
"""

import logging
import uuid
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_authenticated_user
from admin_api.tracking import (
    build_list_unsubscribe_headers,
    generate_unsub_token,
    inject_open_pixel,
    rewrite_html_links,
)
from mail_common.models.config import ServerConfig
from mail_common.models.domain import Domain
from mail_common.models.mailing_list import MailingList, Subscriber, SubscriberStatus
from mail_common.models.message import Message, MessageDirection, MessageStatus
from mail_common.models.queue import OutboundMessage, OutboundStatus
from mail_common.models.sending_event import SendingEvent
from mail_common.models.suppression import Suppression
from mail_common.models.template import EmailTemplate
from mail_common.models.unsubscription import Unsubscription

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["sending"])


class SendMessageRequest(BaseModel):
    """Request body for sending an email via HTTP API."""

    from_: str = Field(
        ..., alias="from", description="Sender address (e.g., 'Name <user@domain.com>')"
    )
    to: list[str] = Field(..., min_length=1, max_length=1000, description="Recipient addresses")
    cc: list[str] = Field(default_factory=list)
    bcc: list[str] = Field(default_factory=list)
    subject: str | None = Field(None, max_length=998)
    text: str | None = Field(None, description="Plain text body")
    html: str | None = Field(None, description="HTML body")
    template: str | None = Field(None, description="Template name to use")
    template_variables: dict[str, str] = Field(default_factory=dict, alias="t:variables")
    tags: list[str] = Field(default_factory=list, max_length=3)
    send_at: datetime | None = Field(
        None, alias="o:deliverytime", description="Scheduled delivery time"
    )
    tracking: bool = Field(True, alias="o:tracking")
    tracking_clicks: bool = Field(True, alias="o:tracking-clicks")
    tracking_opens: bool = Field(True, alias="o:tracking-opens")
    list_id: uuid.UUID | None = Field(
        None,
        alias="o:list-id",
        description="Mailing list ID. Required for marketing emails. Enables List-Unsubscribe headers.",
    )
    headers: dict[str, str] = Field(default_factory=dict, alias="h:X-Custom-Headers")

    model_config = {"populate_by_name": True}


class SendMessageResponse(BaseModel):
    """Response after queuing a message for delivery."""

    id: str
    message: str = "Queued. Thank you."


class BatchSendRequest(BaseModel):
    """Batch send to multiple recipients with per-recipient variables."""

    from_: str = Field(..., alias="from")
    to: list[str]
    subject: str | None = None
    text: str | None = None
    html: str | None = None
    template: str | None = None
    recipient_variables: dict[str, dict[str, str]] = Field(
        default_factory=dict, description="Per-recipient template variables"
    )
    tags: list[str] = Field(default_factory=list)
    send_at: datetime | None = Field(None, alias="o:deliverytime")
    tracking: bool = True

    model_config = {"populate_by_name": True}


def _parse_sender(from_field: str) -> tuple[str, str]:
    """Parse 'Display Name <email>' into (display_name, email)."""
    if "<" in from_field and ">" in from_field:
        name = from_field[: from_field.index("<")].strip().strip('"')
        email = from_field[from_field.index("<") + 1 : from_field.index(">")].strip()
        return name, email
    return "", from_field.strip()


def _render_template(text: str, variables: dict[str, str]) -> str:
    """Simple Jinja2-style variable substitution: {{ var }} -> value."""
    result = text
    for key, value in variables.items():
        result = result.replace("{{" + key + "}}", value)
        result = result.replace("{{ " + key + " }}", value)
    return result


def _build_mime(
    *,
    sender: str,
    sender_name: str,
    to: list[str],
    cc: list[str],
    subject: str,
    text: str | None,
    html: str | None,
    headers: dict[str, str],
) -> bytes:
    """Build a MIME message and return raw bytes."""
    msg = MIMEMultipart("alternative")
    msg["From"] = f"{sender_name} <{sender}>" if sender_name else sender
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg["Message-ID"] = f"<{uuid.uuid4()}@{sender.split('@')[-1]}>"

    for hdr_name, hdr_value in headers.items():
        msg[hdr_name] = hdr_value

    if text:
        msg.attach(MIMEText(text, "plain", "utf-8"))
    if html:
        msg.attach(MIMEText(html, "html", "utf-8"))

    return msg.as_bytes()


@router.post("/messages", response_model=SendMessageResponse, status_code=202)
async def send_message(
    body: SendMessageRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> SendMessageResponse:
    """Send an email via HTTP API.

    Validates sender domain, checks suppression lists, resolves templates,
    builds MIME message, and queues for delivery via Kafka.
    """
    sender_name, sender_email = _parse_sender(body.from_)
    sender_domain = sender_email.rsplit("@", 1)[-1].lower()

    # Validate sender domain
    domain_result = await session.execute(
        select(Domain).where(Domain.name == sender_domain, Domain.is_active.is_(True))
    )
    domain = domain_result.scalar_one_or_none()
    if domain is None:
        raise HTTPException(status_code=400, detail=f"Domain '{sender_domain}' is not verified")

    all_recipients = body.to + body.cc + body.bcc

    # Check suppression list
    suppressed_result = await session.execute(
        select(Suppression.address).where(
            Suppression.domain_id == domain.id,
            Suppression.address.in_(all_recipients),
        )
    )
    suppressed = set(suppressed_result.scalars().all())
    active_recipients = [r for r in all_recipients if r not in suppressed]

    if not active_recipients:
        raise HTTPException(status_code=400, detail="All recipients are suppressed")

    # Resolve template if specified
    subject = body.subject or ""
    text_body = body.text
    html_body = body.html

    if body.template:
        tmpl_result = await session.execute(
            select(EmailTemplate).where(
                EmailTemplate.domain_id == domain.id,
                EmailTemplate.name == body.template,
                EmailTemplate.is_active.is_(True),
            )
        )
        tmpl = tmpl_result.scalar_one_or_none()
        if tmpl is None:
            raise HTTPException(status_code=404, detail=f"Template '{body.template}' not found")

        variables = body.template_variables
        if tmpl.subject and not body.subject:
            subject = _render_template(tmpl.subject, variables)
        if tmpl.text_body:
            text_body = _render_template(tmpl.text_body, variables)
        if tmpl.html_body:
            html_body = _render_template(tmpl.html_body, variables)

    if not text_body and not html_body:
        raise HTTPException(status_code=400, detail="Either text or html body is required")

    # --- Marketing mode: list_id present ---
    mailing_list: MailingList | None = None
    hostname = "localhost"

    if body.list_id:
        ml = await session.get(MailingList, body.list_id)
        if ml is None or not ml.is_active:
            raise HTTPException(status_code=400, detail="Mailing list not found or inactive")
        mailing_list = ml

        # Also filter out unsubscribed addresses for this list
        unsub_result = await session.execute(
            select(Unsubscription.address).where(
                Unsubscription.list_id == body.list_id,
                Unsubscription.address.in_([r.lower() for r in active_recipients]),
            )
        )
        unsubscribed = set(unsub_result.scalars().all())
        active_recipients = [r for r in active_recipients if r.lower() not in unsubscribed]

        if not active_recipients:
            raise HTTPException(
                status_code=400, detail="All recipients are suppressed or unsubscribed"
            )

    # Fetch hostname from server config for tracking URLs
    hostname_result = await session.execute(
        select(ServerConfig.value).where(
            ServerConfig.namespace == "server",
            ServerConfig.key == "hostname",
        )
    )
    hostname = hostname_result.scalar_one_or_none() or "localhost"

    msg_id = uuid.uuid4()

    # Apply link tracking and open pixel to HTML if tracking enabled
    extra_headers: dict[str, str] = {}
    if html_body and body.tracking:
        if body.tracking_clicks:
            html_body = rewrite_html_links(
                html_body,
                hostname=hostname,
                message_id=msg_id,
            )
        if body.tracking_opens:
            html_body = inject_open_pixel(
                html_body,
                hostname=hostname,
                message_id=msg_id,
            )

    # Build MIME
    all_headers = {**body.headers, **extra_headers}
    raw = _build_mime(
        sender=sender_email,
        sender_name=sender_name,
        to=body.to,
        cc=body.cc,
        subject=subject,
        text=text_body,
        html=html_body,
        headers=all_headers,
    )

    # Store message
    msg = Message(
        id=msg_id,
        sender=sender_email,
        recipients=[{"address": r} for r in active_recipients],
        subject=subject,
        raw=raw,
        size=len(raw),
        direction=MessageDirection.OUTBOUND,
        status=MessageStatus.RECEIVED,
    )
    session.add(msg)
    await session.flush()

    # Queue for each recipient
    q_status = OutboundStatus.SCHEDULED if body.send_at else OutboundStatus.PENDING
    for recipient in active_recipients:
        # Per-recipient unsub token + List-Unsubscribe headers for marketing mail
        event_metadata: dict[str, Any] = {}
        if mailing_list:
            unsub_token = generate_unsub_token(mailing_list.id, recipient)
            unsub_headers = build_list_unsubscribe_headers(
                hostname=hostname,
                token=unsub_token,
                list_address=mailing_list.address,
            )
            event_metadata = {
                "unsub_token": unsub_token,
                "list_id": str(mailing_list.id),
                "list_unsubscribe": unsub_headers.get("List-Unsubscribe", ""),
            }

        outbound = OutboundMessage(
            id=uuid.uuid4(),
            message_id=msg.id,
            sender=sender_email,
            recipient=recipient,
            status=q_status,
            tags=body.tags,
            scheduled_at=body.send_at,
        )
        session.add(outbound)

        # Record sending event with unsub metadata
        event = SendingEvent(
            message_id=msg.id,
            domain_id=domain.id,
            event_type="queued",
            recipient=recipient,
            tags=body.tags,
            metadata=event_metadata,
        )
        session.add(event)

    await session.flush()

    # Publish to Kafka for delivery
    kafka_producer = request.app.state.kafka_producer
    await kafka_producer.send_and_wait(
        "mail.outbound",
        key=str(msg.id).encode(),
        value=str(msg.id).encode(),
    )

    logger.info(
        "Message queued via HTTP API: %s -> %d recipients (tags=%s, list=%s)",
        sender_email,
        len(active_recipients),
        body.tags,
        str(body.list_id) if body.list_id else "none",
    )

    return SendMessageResponse(id=str(msg.id))
