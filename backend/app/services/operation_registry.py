from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

OPERATION_ID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)
COMPLETED_TTL = timedelta(seconds=120)


class DuplicateOperationError(ValueError):
    pass


class InvalidOperationIdError(ValueError):
    pass


@dataclass
class ActiveOperation:
    operation_id: str
    kind: str
    cancel_event: asyncio.Event
    task: asyncio.Task[Any]
    run_id: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    cancel_requested: bool = False
    completed: bool = False

    def raise_if_cancelled(self) -> None:
        if self.cancel_event.is_set() or self.cancel_requested:
            raise asyncio.CancelledError("USER_CANCELLED")


class OperationRegistry:
    def __init__(self) -> None:
        self._active: dict[str, ActiveOperation] = {}
        self._completed: dict[str, tuple[datetime, str]] = {}
        self._lock = asyncio.Lock()

    async def register_current(self, operation_id: str, *, kind: str) -> ActiveOperation:
        validate_operation_id(operation_id)
        task = asyncio.current_task()
        if task is None:
            raise RuntimeError("Operation registration requires an asyncio task.")
        async with self._lock:
            self._purge_completed_locked()
            if operation_id in self._active:
                raise DuplicateOperationError(f"Duplicate operation id: {operation_id}")
            if operation_id in self._completed:
                raise DuplicateOperationError(f"Completed operation id cannot be reused: {operation_id}")
            operation = ActiveOperation(
                operation_id=operation_id,
                kind=kind,
                cancel_event=asyncio.Event(),
                task=task,
            )
            self._active[operation_id] = operation
            return operation

    async def cancel(self, operation_id: str) -> dict[str, str]:
        validate_operation_id(operation_id)
        async with self._lock:
            self._purge_completed_locked()
            operation = self._active.get(operation_id)
            if operation is None:
                if operation_id in self._completed:
                    return {"status": "already_completed"}
                return {"status": "not_found"}
            if operation.cancel_requested:
                return {"status": "already_cancelling"}
            operation.cancel_requested = True
            operation.cancel_event.set()
            if not operation.task.done() and operation.task is not asyncio.current_task():
                operation.task.cancel()
            return {"status": "cancelling"}

    async def finish(self, operation_id: str, *, status: str = "completed") -> None:
        async with self._lock:
            operation = self._active.pop(operation_id, None)
            if operation is not None:
                operation.completed = True
            self._completed[operation_id] = (datetime.now(UTC), status)
            self._purge_completed_locked()

    async def cancel_all(self) -> None:
        async with self._lock:
            operations = list(self._active.values())
            for operation in operations:
                operation.cancel_requested = True
                operation.cancel_event.set()
                if not operation.task.done():
                    operation.task.cancel()

    async def active_count(self) -> int:
        async with self._lock:
            return len(self._active)

    def _purge_completed_locked(self) -> None:
        cutoff = datetime.now(UTC) - COMPLETED_TTL
        stale = [
            operation_id
            for operation_id, (completed_at, _status) in self._completed.items()
            if completed_at < cutoff
        ]
        for operation_id in stale:
            self._completed.pop(operation_id, None)


def validate_operation_id(operation_id: str) -> None:
    if not OPERATION_ID_PATTERN.fullmatch(operation_id):
        raise InvalidOperationIdError("Operation ID must be a UUID.")


operation_registry = OperationRegistry()
