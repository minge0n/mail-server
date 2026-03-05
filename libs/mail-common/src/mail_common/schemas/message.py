"""Pydantic schemas for mail messages and delivery results."""

from typing import Any

from pydantic import BaseModel


class MessageEnvelope(BaseModel):
    """Envelope info extracted from an SMTP session."""

    sender: str
    recipients: list[dict[str, str]]  # [{"address": ..., "mailbox_id": ..., "folder": ...}]
    sender_ip: str = ""
    helo_domain: str = ""
    authenticated_user: str | None = None


class DeliveryResult(BaseModel):
    """Result of delivering a message to a mailbox."""

    mailbox_id: str
    folder: str = "INBOX"
    success: bool = True
    error: str | None = None


class FilterResult(BaseModel):
    """Result from a single spam filter."""

    filter_name: str
    score: float = 0.0
    action: str = "accept"  # accept | quarantine | reject
    details: dict[str, Any] | None = None
