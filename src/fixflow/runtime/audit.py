from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from fixflow.domain.models import AuditEvent, PatchTask, utc_now


class AuditLog:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def record(self, task: PatchTask, actor: str, action: str, detail: str) -> AuditEvent:
        event = AuditEvent(
            timestamp=utc_now().isoformat(),
            actor=actor,
            action=action,
            detail=detail,
            state=task.state.value,
        )
        path = self.root / f"{task.id}.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(event), ensure_ascii=True) + "\n")
        return event

    def read(self, task_id: str) -> list[dict]:
        path = self.root / f"{task_id}.jsonl"
        if not path.exists():
            return []
        events: list[dict] = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    events.append(json.loads(line))
        return events
