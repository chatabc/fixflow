from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from fixflow.domain.models import RepositorySource


class JsonRepositorySourceStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, source: RepositorySource) -> None:
        path = self._path_for(source.repository)
        with path.open("w", encoding="utf-8") as handle:
            json.dump(source.to_dict(), handle, indent=2, ensure_ascii=True)

    def load(self, repository: str) -> RepositorySource:
        path = self._path_for(repository)
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return RepositorySource(**payload)

    def exists(self, repository: str) -> bool:
        return self._path_for(repository).exists()

    def list_sources(self) -> list[RepositorySource]:
        sources: list[RepositorySource] = []
        for path in sorted(self.root.glob("*.json")):
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            sources.append(RepositorySource(**payload))
        return sources

    def _path_for(self, repository: str) -> Path:
        return self.root / f"{quote(repository, safe='')}.json"