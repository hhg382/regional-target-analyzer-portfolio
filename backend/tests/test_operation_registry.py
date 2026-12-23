from __future__ import annotations

import asyncio
import uuid

import pytest
from app.services.operation_registry import (
    DuplicateOperationError,
    InvalidOperationIdError,
    OperationRegistry,
    validate_operation_id,
)


def test_operation_registry_tracks_cancel_and_completion_states():
    async def scenario():
        registry = OperationRegistry()
        operation_id = str(uuid.uuid4())
        operation = await registry.register_current(operation_id, kind="analysis")

        assert await registry.active_count() == 1
        with pytest.raises(DuplicateOperationError):
            await registry.register_current(operation_id, kind="analysis")

        assert await registry.cancel(operation_id) == {"status": "cancelling"}
        assert operation.cancel_event.is_set()
        assert operation.cancel_requested is True
        assert await registry.cancel(operation_id) == {"status": "already_cancelling"}

        await registry.finish(operation_id, status="cancelled")

        assert await registry.active_count() == 0
        assert await registry.cancel(operation_id) == {"status": "already_completed"}
        assert await registry.cancel(str(uuid.uuid4())) == {"status": "not_found"}

    asyncio.run(scenario())


def test_operation_id_validation_rejects_non_uuid_values():
    validate_operation_id(str(uuid.uuid4()))

    with pytest.raises(InvalidOperationIdError):
        validate_operation_id("../not-a-run-id")
