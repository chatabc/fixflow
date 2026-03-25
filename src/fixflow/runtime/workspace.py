from pathlib import Path
import re


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "task"


class WorkspaceManager:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def prepare(self, task_id: str, repository: str) -> Path:
        directory = self.root / f"{task_id[:8]}-{slugify(repository)[:48]}"
        directory.mkdir(parents=True, exist_ok=True)
        return directory
