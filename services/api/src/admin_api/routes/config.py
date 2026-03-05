"""Config CRUD endpoints — manage server_config via Dashboard.

All settings stored in PostgreSQL server_config table.
On change, events published to Kafka config.changes topic for real-time propagation.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.kafka import publish
from mail_common.models import ServerConfig
from mail_common.schemas.config import ServerConfigResponse, ServerConfigUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/config", tags=["config"])


@router.get(
    "/{namespace}",
    response_model=list[ServerConfigResponse],
)
async def list_config_by_namespace(
    namespace: str,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[ServerConfig]:
    """List all settings in a namespace."""
    result = await session.execute(
        select(ServerConfig).where(ServerConfig.namespace == namespace).order_by(ServerConfig.key)
    )
    return list(result.scalars().all())


@router.get(
    "/{namespace}/{key}",
    response_model=ServerConfigResponse,
)
async def get_config(
    namespace: str,
    key: str,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> ServerConfig:
    """Get a single config setting. Returns 404 if not found."""
    result = await session.execute(
        select(ServerConfig).where(
            ServerConfig.namespace == namespace,
            ServerConfig.key == key,
        )
    )
    config_entry = result.scalar_one_or_none()
    if config_entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Setting not found: {namespace}/{key}",
        )
    return config_entry


@router.put(
    "/{namespace}/{key}",
    response_model=ServerConfigResponse,
)
async def upsert_config(
    namespace: str,
    key: str,
    body: ServerConfigUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> ServerConfig:
    """Upsert a config setting. Publishes change event to Kafka config.changes topic."""
    result = await session.execute(
        select(ServerConfig).where(
            ServerConfig.namespace == namespace,
            ServerConfig.key == key,
        )
    )
    config_entry = result.scalar_one_or_none()
    old_value = None

    user_id = user.get("sub")

    if config_entry is None:
        # Insert
        config_entry = ServerConfig(
            namespace=namespace,
            key=key,
            value=body.value,
            updated_by=user_id,
        )
        session.add(config_entry)
    else:
        # Update
        old_value = config_entry.value
        config_entry.value = body.value
        config_entry.updated_by = user_id

    await session.flush()

    # Publish to Kafka config.changes topic
    kafka_producer = request.app.state.kafka_producer
    await publish(
        producer=kafka_producer,
        topic="config.changes",
        key=f"{namespace}.{key}",
        data={
            "namespace": namespace,
            "key": key,
            "old_value": old_value,
            "new_value": body.value,
            "changed_by": str(user_id) if user_id else None,
            "timestamp": datetime.now(UTC).isoformat(),
        },
    )

    logger.info("Config updated: %s/%s by %s", namespace, key, user_id)
    return config_entry
