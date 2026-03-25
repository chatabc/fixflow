from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from fixflow.domain.models import FileEdit, IssueRef
from fixflow.runtime.editing import (
    delete_text_in_file,
    insert_text_in_file,
    replace_pattern_in_file,
)


@dataclass(slots=True)
class PatchApplication:
    strategy_name: str | None
    edits: list[FileEdit]


class PatchStrategy:
    name = "patch-strategy"

    def matches(self, issue: IssueRef) -> bool:
        raise NotImplementedError

    def apply(self, issue: IssueRef, repository_path: Path) -> list[FileEdit]:
        raise NotImplementedError


class SqlInjectionPatchStrategy(PatchStrategy):
    name = "sql_injection_parameterization"

    def matches(self, issue: IssueRef) -> bool:
        combined = f"{issue.title} {issue.description}".lower()
        labels = {label.lower() for label in issue.labels}
        return "sql" in combined or "sql-injection" in labels

    def apply(self, issue: IssueRef, repository_path: Path) -> list[FileEdit]:
        edits = [
            delete_text_in_file(
                repository_path=repository_path,
                relative_path="app/search.py",
                text_to_delete='    query = f"SELECT id, username FROM users WHERE username = \'{username}\'"\n',
                summary="Remove the unsafe SQL string interpolation.",
            ),
            delete_text_in_file(
                repository_path=repository_path,
                relative_path="app/search.py",
                text_to_delete="    params = ()\n",
                summary="Remove the empty parameter tuple used by the vulnerable query.",
            ),
            insert_text_in_file(
                repository_path=repository_path,
                relative_path="app/search.py",
                anchor_text="def build_user_lookup_query(username: str) -> tuple[str, tuple[str, ...]]:\n",
                text_to_insert=(
                    '    query = "SELECT id, username FROM users WHERE username = %s"\n'
                    '    params = (username,)\n'
                ),
                summary="Insert a parameterized query and bind the username input.",
                position="after",
            ),
        ]
        return [edit for edit in edits if edit]


class DependencyVersionPatchStrategy(PatchStrategy):
    name = "dependency_version_upgrade"

    def matches(self, issue: IssueRef) -> bool:
        combined = f"{issue.title} {issue.description}".lower()
        labels = {label.lower() for label in issue.labels}
        return (
            "dependency" in combined
            or "requirements" in combined
            or "dependency-upgrade" in labels
            or "supply-chain" in labels
        )

    def apply(self, issue: IssueRef, repository_path: Path) -> list[FileEdit]:
        edit = replace_pattern_in_file(
            repository_path=repository_path,
            relative_path="requirements.txt",
            pattern=r"\ufeff?requests==2\.25\.0",
            replacement="requests==2.31.0",
            summary="Upgrade the vulnerable dependency pin to the known safe version.",
            count=1,
            flags=re.MULTILINE,
            noop_if_text_present="requests==2.31.0",
        )
        return [edit] if edit else []


class DeterministicPatcher:
    def __init__(self, strategies: list[PatchStrategy] | None = None) -> None:
        self.strategies = strategies or [
            SqlInjectionPatchStrategy(),
            DependencyVersionPatchStrategy(),
        ]

    def apply(self, issue: IssueRef, repository_path: Path) -> PatchApplication:
        for strategy in self.strategies:
            if strategy.matches(issue):
                edits = strategy.apply(issue, repository_path)
                return PatchApplication(strategy_name=strategy.name, edits=edits)
        return PatchApplication(strategy_name=None, edits=[])
