"""Real-time progress tracking for background download / upload tasks."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TaskProgress:
    """Snapshot of a single running task."""

    task_id: str
    user_id: int
    action: str  # "Downloading" or "Uploading"
    current: int = 0
    total: int = 0
    speed: float = 0.0
    eta: float = 0.0
    percentage: float = 0.0
    start_time: float = field(default_factory=time.time)
    dc_id: Optional[int] = None
    cancelled: bool = False


class ProgressTracker:
    """In-memory map of *task_id → TaskProgress*.

    The tracker is designed to work with Kurigram's ``progress`` callback
    argument on ``download_media`` / ``send_video``.
    """

    def __init__(self) -> None:
        self._tasks: dict[str, TaskProgress] = {}
        self._lock = asyncio.Lock()

    # -- lifecycle ----------------------------------------------------------

    async def create(
        self,
        task_id: str,
        user_id: int,
        action: str,
        total: int = 0,
    ) -> TaskProgress:
        async with self._lock:
            task = TaskProgress(
                task_id=task_id,
                user_id=user_id,
                action=action,
                total=total,
            )
            self._tasks[task_id] = task
            return task

    async def remove(self, task_id: str) -> None:
        async with self._lock:
            self._tasks.pop(task_id, None)

    # -- updates ------------------------------------------------------------

    async def update(
        self, task_id: str, current: int, total: int,
    ) -> Optional[TaskProgress]:
        async with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            elapsed = time.time() - task.start_time
            task.current = current
            task.total = max(total, 1)
            task.percentage = (current / task.total) * 100
            task.speed = current / elapsed if elapsed > 0 else 0
            remaining = task.total - current
            task.eta = remaining / task.speed if task.speed > 0 else 0
            return task

    async def get(self, task_id: str) -> Optional[TaskProgress]:
        async with self._lock:
            return self._tasks.get(task_id)

    # -- cancellation -------------------------------------------------------

    async def cancel(self, task_id: str) -> bool:
        async with self._lock:
            task = self._tasks.get(task_id)
            if task:
                task.cancelled = True
                return True
            return False

    async def is_cancelled(self, task_id: str) -> bool:
        async with self._lock:
            task = self._tasks.get(task_id)
            return task.cancelled if task else False

    # -- kurigram callback factory ------------------------------------------

    def make_progress_callback(
        self, task_id: str,
    ) -> Callable[[int, int], Coroutine]:
        """Return an ``async def cb(current, total)`` for Kurigram."""
        tracker = self

        async def _callback(current: int, total: int) -> None:
            task = await tracker.get(task_id)
            if task and task.cancelled:
                raise asyncio.CancelledError("Task cancelled by user")
            await tracker.update(task_id, current, total)

        return _callback

    # -- formatting helpers (static) ----------------------------------------

    @staticmethod
    def format_bytes(size: int) -> str:
        if size <= 0:
            return "0 B"
        units = ("B", "KB", "MB", "GB", "TB")
        idx = 0
        fsize = float(size)
        while fsize >= 1024 and idx < len(units) - 1:
            fsize /= 1024
            idx += 1
        return f"{fsize:.2f} {units[idx]}" if idx > 0 else f"{int(fsize)} B"

    @staticmethod
    def format_eta(seconds: float) -> str:
        if seconds <= 0:
            return "0s"
        secs = int(seconds)
        if secs < 60:
            return f"{secs}s"
        minutes, secs = divmod(secs, 60)
        if minutes < 60:
            return f"{minutes}m {secs}s" if secs else f"{minutes}m"
        hours, minutes = divmod(minutes, 60)
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
