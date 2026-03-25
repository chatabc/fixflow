from __future__ import annotations

import json
from pathlib import Path

from fixflow.domain.models import PatchTask


class JsonTaskStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, task: PatchTask) -> None:
        path = self.root / f"{task.id}.json"
        with path.open("w", encoding="utf-8") as handle:
            json.dump(task.to_dict(), handle, indent=2, ensure_ascii=True)

    def load(self, task_id: str) -> PatchTask:
        path = self.root / f"{task_id}.json"
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return PatchTask.from_dict(payload)

    def exists(self, task_id: str) -> bool:
        return (self.root / f"{task_id}.json").exists()

    def list_tasks(self) -> list[PatchTask]:
        tasks: list[PatchTask] = []
        for path in sorted(self.root.glob("*.json")):
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            tasks.append(PatchTask.from_dict(payload))
        return tasks
