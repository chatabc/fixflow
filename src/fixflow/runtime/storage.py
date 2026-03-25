from __future__ import annotations

import json
from pathlib import Path

from fixflow.domain.models import PatchTask


class JsonTaskStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, task_id: str) -> Path:
        return self.root / f"{task_id}.json"

    def save(self, task: PatchTask) -> Path:
        path = self._path_for(task.task_id)
        path.write_text(json.dumps(task.to_dict(), indent=2), encoding="utf-8")
        return path

    def load(self, task_id: str) -> PatchTask:
        path = self._path_for(task_id)
        payload = json.loads(path.read_text(encoding="utf-8"))
        return PatchTask.from_dict(payload)

    def exists(self, task_id: str) -> bool:
        return self._path_for(task_id).exists()
