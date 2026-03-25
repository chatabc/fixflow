from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4


CLONE_STRATEGIES = ("auto", "copy", "git_clone")
PR_PUBLICATION_MODES = ("record_only", "github_cli")


def utc_now() -> datetime:
    return datetime.now(UTC)


class TaskState(str, Enum):
    TRIAGE = "triage"
    PLANNED = "planned"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTING = "executing"
    VALIDATED = "validated"
    PR_READY = "pr_ready"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(slots=True)
class RepositorySource:
    repository: str
    provider: str = "manual"
    repository_clone_url: str | None = None
    local_repository_path: str | None = None
    clone_url_template: str | None = None
    repository_ref: str | None = None
    clone_strategy: str = "auto"
    allow_network_clone: bool = False
    credential_env_var: str | None = None
    require_credential: bool = False
    allow_branch_push: bool = False
    publish_credential_env_var: str | None = None
    require_publish_credential: bool = False
    allow_pr_publication: bool = False
    pr_publication_mode: str = "record_only"
    pr_credential_env_var: str | None = None
    require_pr_credential: bool = False
    pr_base_branch: str | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RepositoryProvenance:
    repository: str
    provider: str
    source_kind: str
    source_location: str
    requested_ref: str | None = None
    preparation_mode: str = ""
    clone_strategy: str = "auto"
    network_clone_allowed: bool = False
    credential_env_var: str | None = None
    credential_required: bool = False
    credential_present: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class GitHubWebhookContext:
    event_name: str
    action: str
    delivery_id: str | None = None
    sender_login: str | None = None
    signature_verified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class GitHubDeliveryRecord:
    delivery_id: str
    event_name: str
    action: str
    repository: str
    issue_external_id: str
    task_id: str | None = None
    sender_login: str | None = None
    signature_verified: bool = False
    attempt_count: int = 1
    conflict_count: int = 0
    last_conflict_at: str | None = None
    last_conflict_detail: str = ""
    conflict_acknowledged_at: str | None = None
    conflict_acknowledged_by: str | None = None
    conflict_acknowledgement_note: str = ""
    first_seen_at: str = field(default_factory=lambda: utc_now().isoformat())
    last_seen_at: str = field(default_factory=lambda: utc_now().isoformat())

    def touch(self) -> None:
        self.attempt_count += 1
        self.last_seen_at = utc_now().isoformat()

    def record_conflict(self, detail: str) -> None:
        self.conflict_count += 1
        self.last_conflict_detail = detail
        self.last_conflict_at = utc_now().isoformat()
        self.last_seen_at = self.last_conflict_at
        self.conflict_acknowledged_at = None
        self.conflict_acknowledged_by = None
        self.conflict_acknowledgement_note = ""

    def acknowledge_conflict(self, actor: str, note: str) -> None:
        acknowledged_at = utc_now().isoformat()
        self.conflict_acknowledged_at = acknowledged_at
        self.conflict_acknowledged_by = actor
        self.conflict_acknowledgement_note = note
        self.last_seen_at = acknowledged_at

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class IssueRef:
    provider: str
    repository: str
    external_id: str
    title: str
    description: str
    severity: str
    labels: list[str] = field(default_factory=list)
    local_repository_path: str | None = None
    repository_clone_url: str | None = None
    repository_ref: str | None = None
    validation_command: str | None = None


@dataclass(slots=True)
class PlanStep:
    key: str
    title: str
    detail: str


@dataclass(slots=True)
class FileEdit:
    path: str
    operation: str
    summary: str
    before_text: str
    after_text: str
    unified_diff: str
    lines_added: int = 0
    lines_removed: int = 0


@dataclass(slots=True)
class DiffStats:
    files_changed: int = 0
    lines_added: int = 0
    lines_removed: int = 0


@dataclass(slots=True)
class PreparedCommit:
    commit_sha: str
    message: str
    author_name: str
    author_email: str
    post_commit_git_status: str = ""


@dataclass(slots=True)
class PublicationResult:
    provider: str
    remote_url: str
    remote_branch: str
    published_commit_sha: str
    push_output: str = ""
    published_at: str = field(default_factory=lambda: utc_now().isoformat())
    credential_env_var: str | None = None
    credential_required: bool = False
    credential_present: bool = False


@dataclass(slots=True)
class PullRequestPublicationResult:
    provider: str
    repository: str
    base_branch: str
    head_branch: str
    title: str
    url: str
    external_id: str
    publication_mode: str = "record_only"
    publication_output: str = ""
    published_at: str = field(default_factory=lambda: utc_now().isoformat())
    credential_env_var: str | None = None
    credential_required: bool = False
    credential_present: bool = False




@dataclass(slots=True)
class ExecutionResult:
    success: bool
    commands: list[str]
    validation_summary: str
    return_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    prepared_repository_path: str | None = None
    prepared_branch_name: str | None = None
    git_status: str = ""
    git_diff_stat: str = ""
    changed_files: list[str] = field(default_factory=list)
    patch_strategy: str | None = None
    edits: list[FileEdit] = field(default_factory=list)
    unified_diff: str = ""
    diff_stats: DiffStats = field(default_factory=DiffStats)
    repository_provenance: RepositoryProvenance | None = None
    prepared_commit: PreparedCommit | None = None


@dataclass(slots=True)
class PullRequestDraft:
    title: str
    body: str
    branch_name: str


@dataclass(slots=True)
class AuditEvent:
    timestamp: str
    actor: str
    action: str
    detail: str
    state: str


@dataclass(slots=True)
class PatchTask:
    issue: IssueRef
    id: str = field(default_factory=lambda: uuid4().hex)
    state: TaskState = TaskState.TRIAGE
    plan: list[PlanStep] = field(default_factory=list)
    repository_source: RepositorySource | None = None
    workspace_path: str | None = None
    execution_result: ExecutionResult | None = None
    publication_result: PublicationResult | None = None
    pull_request_result: PullRequestPublicationResult | None = None
    pr_draft: PullRequestDraft | None = None
    created_at: str = field(default_factory=lambda: utc_now().isoformat())
    updated_at: str = field(default_factory=lambda: utc_now().isoformat())

    def touch(self) -> None:
        self.updated_at = utc_now().isoformat()

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["state"] = self.state.value
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "PatchTask":
        issue = IssueRef(**payload["issue"])
        plan = [PlanStep(**item) for item in payload.get("plan", [])]
        repository_source = None
        if payload.get("repository_source"):
            repository_source = RepositorySource(**payload["repository_source"])
        execution_result = None
        if payload.get("execution_result"):
            execution_result_payload = dict(payload["execution_result"])
            execution_result_payload["edits"] = [FileEdit(**item) for item in execution_result_payload.get("edits", [])]
            execution_result_payload["diff_stats"] = DiffStats(**execution_result_payload.get("diff_stats", {}))
            if execution_result_payload.get("repository_provenance"):
                execution_result_payload["repository_provenance"] = RepositoryProvenance(
                    **execution_result_payload["repository_provenance"]
                )
            if execution_result_payload.get("prepared_commit"):
                execution_result_payload["prepared_commit"] = PreparedCommit(
                    **execution_result_payload["prepared_commit"]
                )
            execution_result = ExecutionResult(**execution_result_payload)
        publication_result = None
        if payload.get("publication_result"):
            publication_result = PublicationResult(**payload["publication_result"])
        pull_request_result = None
        if payload.get("pull_request_result"):
            pull_request_result = PullRequestPublicationResult(**payload["pull_request_result"])
        pr_draft = None
        if payload.get("pr_draft"):
            pr_draft = PullRequestDraft(**payload["pr_draft"])
        return cls(
            id=payload["id"],
            issue=issue,
            state=TaskState(payload["state"]),
            plan=plan,
            repository_source=repository_source,
            workspace_path=payload.get("workspace_path"),
            execution_result=execution_result,
            publication_result=publication_result,
            pull_request_result=pull_request_result,
            pr_draft=pr_draft,
            created_at=payload["created_at"],
            updated_at=payload["updated_at"],
        )


