from __future__ import annotations

import re
from difflib import unified_diff
from pathlib import Path
from typing import Callable, Literal

from fixflow.domain.models import DiffStats, FileEdit


def _count_diff_lines(unified_diff_text: str) -> tuple[int, int]:
    lines_added = 0
    lines_removed = 0
    for line in unified_diff_text.splitlines():
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            lines_added += 1
        elif line.startswith("-"):
            lines_removed += 1
    return lines_added, lines_removed


def _build_file_edit(
    *,
    relative_path: str,
    operation: str,
    summary: str,
    before_text: str,
    after_text: str,
) -> FileEdit:
    diff = "".join(
        unified_diff(
            before_text.splitlines(keepends=True),
            after_text.splitlines(keepends=True),
            fromfile=f"a/{relative_path}",
            tofile=f"b/{relative_path}",
        )
    )
    lines_added, lines_removed = _count_diff_lines(diff)
    return FileEdit(
        path=relative_path,
        operation=operation,
        summary=summary,
        before_text=before_text,
        after_text=after_text,
        unified_diff=diff,
        lines_added=lines_added,
        lines_removed=lines_removed,
    )


def _apply_edit(
    *,
    repository_path: Path,
    relative_path: str,
    operation: str,
    summary: str,
    transform: Callable[[str], str | None],
) -> FileEdit | None:
    target = repository_path / relative_path
    if not target.exists():
        raise FileNotFoundError(f"Expected edit target does not exist: {target}")

    before_text = target.read_text(encoding="utf-8")
    after_text = transform(before_text)
    if after_text is None or after_text == before_text:
        return None

    target.write_text(after_text, encoding="utf-8")
    return _build_file_edit(
        relative_path=relative_path,
        operation=operation,
        summary=summary,
        before_text=before_text,
        after_text=after_text,
    )


def replace_text_in_file(
    *,
    repository_path: Path,
    relative_path: str,
    old_text: str,
    new_text: str,
    summary: str,
) -> FileEdit | None:
    def transform(before_text: str) -> str | None:
        if new_text in before_text and old_text not in before_text:
            return None
        if old_text not in before_text:
            raise ValueError(f"Could not find expected text in {relative_path}.")
        return before_text.replace(old_text, new_text, 1)

    return _apply_edit(
        repository_path=repository_path,
        relative_path=relative_path,
        operation="replace_text",
        summary=summary,
        transform=transform,
    )


def replace_pattern_in_file(
    *,
    repository_path: Path,
    relative_path: str,
    pattern: str,
    replacement: str,
    summary: str,
    count: int = 0,
    flags: int = 0,
    noop_if_text_present: str | None = None,
) -> FileEdit | None:
    compiled = re.compile(pattern, flags)

    def transform(before_text: str) -> str | None:
        if not compiled.search(before_text):
            if noop_if_text_present and noop_if_text_present in before_text:
                return None
            raise ValueError(f"Could not find expected pattern in {relative_path}.")
        after_text, substitutions = compiled.subn(replacement, before_text, count=count)
        if substitutions == 0:
            return None
        return after_text

    return _apply_edit(
        repository_path=repository_path,
        relative_path=relative_path,
        operation="replace_pattern",
        summary=summary,
        transform=transform,
    )


def insert_text_in_file(
    *,
    repository_path: Path,
    relative_path: str,
    anchor_text: str,
    text_to_insert: str,
    summary: str,
    position: Literal["before", "after"] = "after",
) -> FileEdit | None:
    operation = "insert_before" if position == "before" else "insert_after"

    def transform(before_text: str) -> str | None:
        expected_snippet = f"{text_to_insert}{anchor_text}" if position == "before" else f"{anchor_text}{text_to_insert}"
        if expected_snippet in before_text:
            return None
        anchor_index = before_text.find(anchor_text)
        if anchor_index == -1:
            raise ValueError(f"Could not find insertion anchor in {relative_path}.")
        insert_at = anchor_index if position == "before" else anchor_index + len(anchor_text)
        return before_text[:insert_at] + text_to_insert + before_text[insert_at:]

    return _apply_edit(
        repository_path=repository_path,
        relative_path=relative_path,
        operation=operation,
        summary=summary,
        transform=transform,
    )


def delete_text_in_file(
    *,
    repository_path: Path,
    relative_path: str,
    text_to_delete: str,
    summary: str,
    count: int = 1,
    noop_if_missing: bool = False,
) -> FileEdit | None:
    def transform(before_text: str) -> str | None:
        if text_to_delete not in before_text:
            if noop_if_missing:
                return None
            raise ValueError(f"Could not find text to delete in {relative_path}.")
        return before_text.replace(text_to_delete, "", count)

    return _apply_edit(
        repository_path=repository_path,
        relative_path=relative_path,
        operation="delete_text",
        summary=summary,
        transform=transform,
    )


def calculate_diff_stats(edits: list[FileEdit]) -> DiffStats:
    return DiffStats(
        files_changed=len({edit.path for edit in edits}),
        lines_added=sum(edit.lines_added for edit in edits),
        lines_removed=sum(edit.lines_removed for edit in edits),
    )


def summarize_diff_stats(edits: list[FileEdit]) -> DiffStats:
    return calculate_diff_stats(edits)


def combine_unified_diffs(edits: list[FileEdit]) -> str:
    return "\n\n".join(edit.unified_diff.rstrip() for edit in edits if edit.unified_diff).strip()
