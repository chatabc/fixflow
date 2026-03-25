from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from fixflow.domain.models import GitHubDeliveryRecord


class JsonGitHubDeliveryStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, record: GitHubDeliveryRecord) -> None:
        path = self._path_for(record.delivery_id)
        with path.open("w", encoding="utf-8") as handle:
            json.dump(record.to_dict(), handle, indent=2, ensure_ascii=True)

    def load(self, delivery_id: str) -> GitHubDeliveryRecord:
        path = self._path_for(delivery_id)
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return GitHubDeliveryRecord(**payload)

    def exists(self, delivery_id: str) -> bool:
        return self._path_for(delivery_id).exists()

    def list_records(self) -> list[GitHubDeliveryRecord]:
        records: list[GitHubDeliveryRecord] = []
        for path in sorted(self.root.glob("*.json")):
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            records.append(GitHubDeliveryRecord(**payload))
        return records

    def _path_for(self, delivery_id: str) -> Path:
        return self.root / f"{quote(delivery_id, safe='')}.json"
