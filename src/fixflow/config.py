from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path


@dataclass(slots=True)
class Settings:
    data_root: Path
    tasks_root: Path
    audit_root: Path
    workspace_root: Path
    host: str = "127.0.0.1"
    port: int = 8000
    github_webhook_secret: str | None = None

    @classmethod
    def from_root(cls, root: Path | None = None) -> "Settings":
        data_root = (root or Path(".fixflow")).resolve()
        return cls(
            data_root=data_root,
            tasks_root=data_root / "tasks",
            audit_root=data_root / "audit",
            workspace_root=data_root / "workspaces",
            host=os.getenv("FIXFLOW_HOST", "127.0.0.1"),
            port=int(os.getenv("FIXFLOW_PORT", "8000")),
            github_webhook_secret=(
                os.getenv("FIXFLOW_GITHUB_WEBHOOK_SECRET") or os.getenv("GITHUB_WEBHOOK_SECRET") or None
            ),
        )

    def ensure_directories(self) -> None:
        self.tasks_root.mkdir(parents=True, exist_ok=True)
        self.audit_root.mkdir(parents=True, exist_ok=True)
        self.workspace_root.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings.from_root(Path(os.getenv("FIXFLOW_DATA_ROOT", ".fixflow")))
