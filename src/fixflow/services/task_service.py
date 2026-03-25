from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

from fixflow.domain.models import (
    CLONE_STRATEGIES,
    PR_PUBLICATION_MODES,
    GitHubDeliveryRecord,
    GitHubWebhookContext,
    IssueRef,
    PatchTask,
    PreparedCommit,
    PublicationResult,
    PullRequestPublicationResult,
    RepositoryProvenance,
    RepositorySource,
    TaskState,
)
from fixflow.domain.workflow import WorkflowError, transition
from fixflow.integrations.github import GitHubIssueAdapter
from fixflow.runtime.audit import AuditLog
from fixflow.runtime.delivery_store import JsonGitHubDeliveryStore
from fixflow.runtime.executor import LocalExecutionEngine
from fixflow.runtime.planner import RuleBasedPlanner
from fixflow.runtime.repository_store import JsonRepositorySourceStore
from fixflow.runtime.task_store import JsonTaskStore
from fixflow.runtime.workspace import WorkspaceManager

REVIEW_QUEUE_DEFAULT_STATES = (
    TaskState.WAITING_FOR_APPROVAL,
    TaskState.FAILED,
    TaskState.REJECTED,
    TaskState.PR_READY,
)
REVIEW_QUEUE_FILTERABLE_ATTENTION_FLAGS = (
    "awaiting_approval",
    "pr_ready",
    "review_rejected",
    "execution_failed",
    "pr_draft_available",
    "commit_prepared",
    "publication_pending",
    "publication_failed",
    "branch_published",
    "pr_publication_pending",
    "pr_publication_failed",
    "pr_published",
    "delivery_replayed",
    "delivery_conflict",
    "delivery_conflict_acknowledged",
)
REVIEW_QUEUE_DELIVERY_CONFLICT_STATUSES = ("none", "pending", "acknowledged", "any")
REVIEW_QUEUE_PUBLICATION_STATUSES = ("none", "pending", "failed", "published", "any")
REVIEW_QUEUE_PUBLICATION_FAILURE_CATEGORIES = (
    "none",
    "credential_missing",
    "policy_blocked",
    "target_missing",
    "target_invalid",
    "tool_missing",
    "provider_error",
    "provider_response",
    "task_not_ready",
    "unknown",
    "any",
)
REVIEW_QUEUE_PUBLICATION_RUN_STATES = (
    "none",
    "ready_now",
    "fix_then_run",
    "wait_for_prerequisites",
    "completed",
    "any",
)
REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS = (
    "none",
    "publish_branch",
    "configure_publication_credential",
    "fix_publication_target",
    "install_git",
    "inspect_publication_provider_error",
    "review_publication_policy",
    "prepare_branch_publication_prerequisites",
    "investigate_publication_failure",
    "verify_remote_publication_target",
    "inspect_prepared_worktree",
    "publish_pull_request",
    "configure_pr_publication_credential",
    "install_github_cli",
    "authenticate_github_cli",
    "verify_github_repo_access",
    "inspect_pr_provider_error",
    "review_pr_publication_policy",
    "prepare_pr_publication_prerequisites",
    "investigate_pr_publication_failure",
    "any",
)
BOOLEAN_FILTER_TRUE_VALUES = {"1", "true", "yes", "y", "on"}
BOOLEAN_FILTER_FALSE_VALUES = {"0", "false", "no", "n", "off"}

class TaskService:
    def __init__(self, data_root: str | Path = ".fixflow") -> None:
        root = Path(data_root)
        self.store = JsonTaskStore(root / "tasks")
        self.repository_sources = JsonRepositorySourceStore(root / "repositories")
        self.delivery_store = JsonGitHubDeliveryStore(root / "deliveries")
        self.audit = AuditLog(root / "audit")
        self.workspace_manager = WorkspaceManager(root / "workspaces")
        self.planner = RuleBasedPlanner()
        self.executor = LocalExecutionEngine()
        self.github = GitHubIssueAdapter()

    def create_from_issue(
        self,
        issue: IssueRef,
        actor: str = "system",
        pre_plan_events: list[tuple[str, str]] | None = None,
    ) -> PatchTask:
        issue, resolved_source = self._resolve_issue_repository_source(issue)
        task = PatchTask(issue=issue, repository_source=resolved_source)
        for action, detail in pre_plan_events or []:
            self.audit.record(task, actor, action, detail)
        self.audit.record(task, actor, "task.ingested", f"Issue {issue.external_id} ingested.")
        if resolved_source is not None:
            self.audit.record(
                task,
                actor,
                "task.repository_source_resolved",
                self._format_repository_source_detail(issue, resolved_source),
            )
        transition(task, TaskState.PLANNED)
        task.plan = self.planner.generate(issue)
        self.audit.record(task, actor, "task.planned", "Repair plan generated.")
        transition(task, TaskState.WAITING_FOR_APPROVAL)
        self.audit.record(task, actor, "task.waiting_for_approval", "Awaiting reviewer approval.")
        self.store.save(task)
        return task

    def create_task_from_issue_file(self, issue_path: str | Path, actor: str = "system") -> PatchTask:
        issue = self.github.load_issue(issue_path)
        return self.create_from_issue(issue, actor=actor)

    def create_task_from_github_issue_event_file(
        self,
        event_path: str | Path,
        actor: str = "system",
        event_name: str = "issues",
        delivery_id: str | None = None,
        signature: str | None = None,
        secret: str | None = None,
    ) -> PatchTask:
        issue, webhook = self.github.load_issue_webhook(
            event_path,
            event_name=event_name,
            delivery_id=delivery_id,
            signature=signature,
            secret=secret,
        )
        return self._create_task_from_github_webhook(issue, webhook, actor)

    def create_task_from_github_issue_event(
        self,
        payload: dict,
        actor: str = "system",
        event_name: str = "issues",
        delivery_id: str | None = None,
        signature: str | None = None,
        secret: str | None = None,
        raw_body: bytes | None = None,
    ) -> PatchTask:
        issue, webhook = self.github.issue_from_webhook_payload(
            payload,
            event_name=event_name,
            delivery_id=delivery_id,
            signature=signature,
            secret=secret,
            raw_body=raw_body,
        )
        return self._create_task_from_github_webhook(issue, webhook, actor)

    def register_repository_source(self, source: RepositorySource) -> RepositorySource:
        if not source.repository_clone_url and not source.local_repository_path and not source.clone_url_template:
            raise ValueError("Repository source must define repository_clone_url, clone_url_template, or local_repository_path.")
        if source.clone_strategy not in CLONE_STRATEGIES:
            allowed = ", ".join(CLONE_STRATEGIES)
            raise ValueError(f"Unsupported clone strategy '{source.clone_strategy}'. Allowed values: {allowed}.")
        if source.clone_strategy == "git_clone" and not (source.repository_clone_url or source.clone_url_template):
            raise ValueError("Clone strategy 'git_clone' requires repository_clone_url or clone_url_template on the repository source.")
        if source.allow_network_clone and not (source.repository_clone_url or source.clone_url_template):
            raise ValueError("allow_network_clone requires repository_clone_url or clone_url_template on the repository source.")
        if source.require_credential and not source.credential_env_var:
            raise ValueError("require_credential requires credential_env_var on the repository source.")
        if source.require_publish_credential and not source.publish_credential_env_var and not source.credential_env_var:
            raise ValueError("require_publish_credential requires publish_credential_env_var or credential_env_var on the repository source.")
        if source.pr_publication_mode not in PR_PUBLICATION_MODES:
            allowed = ", ".join(PR_PUBLICATION_MODES)
            raise ValueError(f"Unsupported pr_publication_mode '{source.pr_publication_mode}'. Allowed values: {allowed}.")
        if source.require_pr_credential and not source.pr_credential_env_var and not source.publish_credential_env_var and not source.credential_env_var:
            raise ValueError(
                "require_pr_credential requires pr_credential_env_var, publish_credential_env_var, or credential_env_var on the repository source."
            )
        self.repository_sources.save(source)
        return source

    def get_repository_source(self, repository: str) -> RepositorySource:
        return self.repository_sources.load(repository)

    def list_repository_sources(self) -> list[RepositorySource]:
        return self.repository_sources.list_sources()

    def get_delivery_record(self, delivery_id: str) -> GitHubDeliveryRecord:
        return self.delivery_store.load(delivery_id)

    def list_delivery_records(self) -> list[GitHubDeliveryRecord]:
        return self.delivery_store.list_records()

    def approve_task(self, task_id: str, actor: str = "reviewer", comment: str | None = None) -> PatchTask:
        task = self.store.load(task_id)
        transition(task, TaskState.APPROVED)
        self.audit.record(task, actor, "task.approved", self._format_approval_detail(comment))
        self.store.save(task)
        return task

    def reject_task(self, task_id: str, reason: str, actor: str = "reviewer") -> PatchTask:
        reason = reason.strip()
        if not reason:
            raise ValueError("Rejection reason is required.")
        task = self.store.load(task_id)
        transition(task, TaskState.REJECTED)
        self.audit.record(task, actor, "task.rejected", self._format_rejection_detail(reason))
        self.store.save(task)
        return task

    def resubmit_task(self, task_id: str, actor: str = "reviewer", comment: str | None = None) -> PatchTask:
        task = self.store.load(task_id)
        transition(task, TaskState.WAITING_FOR_APPROVAL)
        self.audit.record(task, actor, "task.resubmitted", self._format_resubmission_detail(comment))
        self.store.save(task)
        return task

    def reopen_task(self, task_id: str, actor: str = "reviewer", comment: str | None = None) -> PatchTask:
        return self.resubmit_task(task_id, actor=actor, comment=comment)

    def acknowledge_delivery_conflict(
        self,
        delivery_id: str,
        note: str,
        actor: str = "operator",
    ) -> GitHubDeliveryRecord:
        note = note.strip()
        if not note:
            raise ValueError("Conflict acknowledgement note is required.")
        record = self.delivery_store.load(delivery_id)
        if record.conflict_count <= 0:
            raise ValueError(f"GitHub delivery '{delivery_id}' has no conflicts to acknowledge.")
        record.acknowledge_conflict(actor, note)
        self.delivery_store.save(record)
        if record.task_id and self.store.exists(record.task_id):
            task = self.store.load(record.task_id)
            self.audit.record(
                task,
                actor,
                "task.webhook_delivery_conflict_acknowledged",
                self._format_delivery_conflict_acknowledged_detail(record),
            )
            self.store.save(task)
        return record

    def execute_task(self, task_id: str, actor: str = "runner") -> PatchTask:
        task = self.store.load(task_id)
        if task.state != TaskState.APPROVED:
            raise WorkflowError("Task must be approved before execution.")

        transition(task, TaskState.EXECUTING)
        self.audit.record(task, actor, "task.executing", "Execution started.")

        workspace = self.workspace_manager.prepare(task.id, task.issue.repository)
        task.workspace_path = str(workspace)
        branch_name = f"fixflow/{task.id[:8]}-{task.issue.external_id.lower()}"

        try:
            task.execution_result = self.executor.execute_validation(
                task.issue,
                workspace,
                branch_name,
                repository_source=task.repository_source,
            )
        except (FileNotFoundError, ValueError) as exc:
            return self._fail_task(task, actor, str(exc))

        if task.execution_result.repository_provenance is not None:
            self.audit.record(
                task,
                actor,
                "task.repository_prepared",
                self._format_repository_prepared_detail(
                    task.execution_result.repository_provenance,
                    task.execution_result.prepared_branch_name,
                ),
            )

        if task.execution_result.changed_files:
            changed = ", ".join(task.execution_result.changed_files)
            strategy = task.execution_result.patch_strategy or "unknown"
            stats = task.execution_result.diff_stats
            detail = (
                f"Applied patch strategy '{strategy}' to: {changed} "
                f"({stats.files_changed} file(s), +{stats.lines_added}/-{stats.lines_removed} lines"
            )
            if task.execution_result.prepared_branch_name:
                detail += f", branch {task.execution_result.prepared_branch_name}"
            if task.execution_result.repository_provenance is not None:
                detail += (
                    f", via {task.execution_result.repository_provenance.provider}/"
                    f"{task.execution_result.repository_provenance.preparation_mode}"
                )
            detail += ")"
            self.audit.record(task, actor, "task.patched", detail)

        if not task.execution_result.success:
            return self._fail_task(task, actor, task.execution_result.validation_summary)

        if task.execution_result.prepared_commit is not None:
            self.audit.record(
                task,
                actor,
                "task.committed",
                self._format_commit_detail(
                    task.execution_result.prepared_commit,
                    task.execution_result.prepared_branch_name,
                ),
            )

        transition(task, TaskState.VALIDATED)
        self.audit.record(task, actor, "task.validated", task.execution_result.validation_summary)
        task.pr_draft = self.github.build_pr_draft(task)
        transition(task, TaskState.PR_READY)
        self.audit.record(task, actor, "task.pr_ready", "PR draft prepared.")
        self.store.save(task)
        return task

    def publish_task(self, task_id: str, actor: str = "publisher") -> PatchTask:
        task = self.store.load(task_id)
        if task.state != TaskState.PR_READY:
            raise WorkflowError("Task must be PR-ready before branch publication.")
        if task.publication_result is not None:
            return task
        if task.execution_result is None or task.execution_result.prepared_commit is None:
            raise ValueError("Task does not have a prepared commit to publish.")
        if task.execution_result.prepared_repository_path is None or task.execution_result.prepared_branch_name is None:
            raise ValueError("Task does not have a prepared repository path or branch to publish.")

        repository_path = Path(task.execution_result.prepared_repository_path)
        try:
            publication_result = self.executor.publish_prepared_branch(
                task.issue,
                repository_path,
                task.execution_result.prepared_branch_name,
                task.execution_result.prepared_commit,
                repository_source=task.repository_source,
            )
        except (FileNotFoundError, ValueError) as exc:
            self.audit.record(task, actor, "task.publish_failed", str(exc))
            self.store.save(task)
            raise

        task.publication_result = publication_result
        self.audit.record(task, actor, "task.published", self._format_publication_detail(publication_result))
        task.pr_draft = self.github.build_pr_draft(task)
        self.store.save(task)
        return task

    def retry_publish_task(self, task_id: str, actor: str = "publisher", note: str | None = None) -> PatchTask:
        task = self.store.load(task_id)
        audit_events = self.audit_history(task.id)
        if self._publication_status(task, audit_events) != "failed":
            raise ValueError("Task does not have a failed branch publication to retry.")
        latest_failure = self._build_publication_attempt_summary(audit_events)["latest_failure"]
        self.audit.record(
            task,
            actor,
            "task.publish_retry_requested",
            self._format_retry_request_detail("Branch publication retry requested", latest_failure, note),
        )
        self.store.save(task)
        return self.publish_task(task_id, actor=actor)

    def publish_pull_request(self, task_id: str, actor: str = "publisher") -> PatchTask:
        task = self.store.load(task_id)
        if task.state != TaskState.PR_READY:
            raise WorkflowError("Task must be PR-ready before PR publication.")
        if task.pull_request_result is not None:
            return task
        if task.publication_result is None:
            raise ValueError("Task must publish its prepared branch before PR publication.")
        if task.pr_draft is None:
            raise ValueError("Task does not have a prepared PR draft to publish.")
        if task.repository_source is None:
            raise ValueError("PR publication requires a registered repository source.")

        try:
            pull_request_result = self.github.publish_pull_request(task, task.repository_source)
        except (FileNotFoundError, ValueError) as exc:
            self.audit.record(task, actor, "task.pr_publish_failed", str(exc))
            self.store.save(task)
            raise

        task.pull_request_result = pull_request_result
        self.audit.record(task, actor, "task.pr_published", self._format_pull_request_detail(pull_request_result))
        task.pr_draft = self.github.build_pr_draft(task)
        self.store.save(task)
        return task

    def retry_publish_pull_request(self, task_id: str, actor: str = "publisher", note: str | None = None) -> PatchTask:
        task = self.store.load(task_id)
        audit_events = self.audit_history(task.id)
        if self._pr_publication_status(task, audit_events) != "failed":
            raise ValueError("Task does not have a failed PR publication to retry.")
        latest_failure = self._build_pr_publication_attempt_summary(audit_events)["latest_failure"]
        self.audit.record(
            task,
            actor,
            "task.pr_publish_retry_requested",
            self._format_retry_request_detail("PR publication retry requested", latest_failure, note),
        )
        self.store.save(task)
        return self.publish_pull_request(task_id, actor=actor)

    def get_branch_publication_preflight(self, task_id: str) -> dict:
        return self.publication_preflight(task_id)

    def get_pr_publication_preflight(self, task_id: str) -> dict:
        return self.pr_publication_preflight(task_id)

    def complete_task(self, task_id: str, actor: str = "reviewer") -> PatchTask:
        task = self.store.load(task_id)
        if task.state == TaskState.COMPLETED:
            return task
        if task.state != TaskState.PR_READY:
            raise WorkflowError("Task must be PR-ready before completion.")
        transition(task, TaskState.COMPLETED)
        self.audit.record(task, actor, "task.completed", "Task completed in demo mode.")
        self.store.save(task)
        return task

    def get_task(self, task_id: str) -> PatchTask:
        return self.store.load(task_id)

    def show_task(self, task_id: str) -> PatchTask:
        return self.get_task(task_id)

    def list_tasks(self) -> list[PatchTask]:
        return self.store.list_tasks()

    def audit_history(self, task_id: str) -> list[dict]:
        return self.audit.read(task_id)

    def publication_preflight(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        audit_events = self.audit_history(task.id)
        return self._build_publication_preflight(task, audit_events)

    def pr_publication_preflight(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        audit_events = self.audit_history(task.id)
        return self._build_pr_publication_preflight(task, audit_events)

    def publication_doctor(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        audit_events = self.audit_history(task.id)
        return self._build_publication_doctor(task, audit_events)

    def pr_publication_doctor(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        audit_events = self.audit_history(task.id)
        return self._build_pr_publication_doctor(task, audit_events)

    def review_queue(
        self,
        states: list[str | TaskState] | None = None,
        attention_flags: list[str] | None = None,
        needs_attention: bool | str | None = None,
        delivery_conflict_status: str | None = None,
        publication_status: str | None = None,
        pr_publication_status: str | None = None,
        publication_failure_category: str | None = None,
        pr_publication_failure_category: str | None = None,
        publication_next_action: str | None = None,
        pr_publication_next_action: str | None = None,
        publication_doctor_action: str | None = None,
        pr_publication_doctor_action: str | None = None,
        publication_run_state: str | None = None,
        pr_publication_run_state: str | None = None,
        replayed_only: bool | str | None = None,
        repository: str | None = None,
        severity: str | None = None,
    ) -> list[dict]:
        selected_states = self._normalize_review_states(states)
        required_attention_flags = self._normalize_attention_flags(attention_flags)
        normalized_needs_attention = self._normalize_optional_bool_filter(needs_attention, "needs_attention")
        normalized_conflict_status = self._normalize_delivery_conflict_status(delivery_conflict_status)
        normalized_publication_status = self._normalize_publication_status(publication_status, "publication_status")
        normalized_pr_publication_status = self._normalize_publication_status(pr_publication_status, "pr_publication_status")
        normalized_publication_failure_category = self._normalize_publication_failure_category(
            publication_failure_category,
            "publication_failure_category",
        )
        normalized_pr_publication_failure_category = self._normalize_publication_failure_category(
            pr_publication_failure_category,
            "pr_publication_failure_category",
        )
        normalized_publication_next_action = self._normalize_publication_next_action(
            publication_next_action,
            "publication_next_action",
        )
        normalized_pr_publication_next_action = self._normalize_publication_next_action(
            pr_publication_next_action,
            "pr_publication_next_action",
        )
        normalized_publication_doctor_action = self._normalize_publication_next_action(
            publication_doctor_action,
            "publication_doctor_action",
        )
        normalized_pr_publication_doctor_action = self._normalize_publication_next_action(
            pr_publication_doctor_action,
            "pr_publication_doctor_action",
        )
        normalized_publication_run_state = self._normalize_publication_run_state(
            publication_run_state,
            "publication_run_state",
        )
        normalized_pr_publication_run_state = self._normalize_publication_run_state(
            pr_publication_run_state,
            "pr_publication_run_state",
        )
        normalized_replayed_only = self._normalize_optional_bool_filter(replayed_only, "replayed_only")
        normalized_repository = repository.strip().lower() if repository and repository.strip() else None
        normalized_severity = severity.strip().lower() if severity and severity.strip() else None
        latest_deliveries = self._latest_delivery_records_by_task_id()
        items: list[dict] = []
        for task in self.list_tasks():
            if task.state not in selected_states:
                continue
            audit_events = self.audit_history(task.id)
            item = self._build_review_queue_item(
                task,
                audit_events,
                latest_deliveries.get(task.id),
            )
            if not self._review_queue_item_matches_filters(
                item,
                required_attention_flags=required_attention_flags,
                needs_attention=normalized_needs_attention,
                delivery_conflict_status=normalized_conflict_status,
                publication_status=normalized_publication_status,
                pr_publication_status=normalized_pr_publication_status,
                publication_failure_category=normalized_publication_failure_category,
                pr_publication_failure_category=normalized_pr_publication_failure_category,
                publication_next_action=normalized_publication_next_action,
                pr_publication_next_action=normalized_pr_publication_next_action,
                publication_doctor_action=normalized_publication_doctor_action,
                pr_publication_doctor_action=normalized_pr_publication_doctor_action,
                publication_run_state=normalized_publication_run_state,
                pr_publication_run_state=normalized_pr_publication_run_state,
                replayed_only=normalized_replayed_only,
                repository=normalized_repository,
                severity=normalized_severity,
            ):
                continue
            items.append(item)
        items.sort(key=lambda item: item["updated_at"], reverse=True)
        items.sort(key=lambda item: self._review_state_sort_key(item["state"]))
        return items

    def review_packet(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        audit_events = self.audit_history(task.id)
        latest_delivery = self._latest_delivery_records_by_task_id().get(task.id)
        latest_audit = audit_events[-1] if audit_events else None
        review_focus = self._review_focus(task)
        review_focus_detail = self._review_focus_detail(task, audit_events, latest_audit, latest_delivery)
        attention_flags = self._build_attention_flags(task, audit_events, latest_delivery)
        delivery_conflict_status = self._delivery_conflict_status(latest_delivery)
        publication_status = self._publication_status(task, audit_events)
        pr_publication_status = self._pr_publication_status(task, audit_events)
        delivery_replayed = self._delivery_replayed(latest_delivery)
        latest_review_decision = self._extract_latest_review_decision(audit_events)
        task_payload = task.to_dict()
        execution_payload = task_payload.get("execution_result")
        delivery_payload = latest_delivery.to_dict() if latest_delivery is not None else None
        audit_summary = self._build_audit_summary(audit_events)
        publication_attempts = audit_summary["publication_attempts"]
        pr_publication_attempts = audit_summary["pr_publication_attempts"]
        publication_preflight = self._build_publication_preflight(
            task,
            audit_events,
            publication_attempts=publication_attempts,
        )
        pr_publication_preflight = self._build_pr_publication_preflight(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
        )
        publication_doctor = self._build_publication_doctor(
            task,
            audit_events,
            publication_attempts=publication_attempts,
            preflight=publication_preflight,
        )
        pr_publication_doctor = self._build_pr_publication_doctor(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
            preflight=pr_publication_preflight,
        )
        publication_next_action_key = publication_preflight["next_action_key"]
        publication_next_action = publication_preflight["next_action"]
        pr_publication_next_action_key = pr_publication_preflight["next_action_key"]
        pr_publication_next_action = pr_publication_preflight["next_action"]
        publication_doctor_action_key = publication_doctor["doctor_action_key"]
        publication_doctor_action = publication_doctor["doctor_action"]
        pr_publication_doctor_action_key = pr_publication_doctor["doctor_action_key"]
        pr_publication_doctor_action = pr_publication_doctor["doctor_action"]
        publication_run_state_key = publication_doctor["run_state_key"]
        publication_run_state = publication_doctor["run_state"]
        pr_publication_run_state_key = pr_publication_doctor["run_state_key"]
        pr_publication_run_state = pr_publication_doctor["run_state"]
        task_payload["review_focus_key"] = review_focus
        task_payload["review_focus"] = review_focus_detail
        task_payload["attention_flags"] = attention_flags
        task_payload["needs_attention"] = self._task_needs_attention(task, audit_events, latest_delivery)
        task_payload["delivery_conflict_status"] = delivery_conflict_status
        task_payload["publication_status"] = publication_status
        task_payload["pr_publication_status"] = pr_publication_status
        task_payload["publication_failure_category"] = publication_attempts["latest_failure_category"] or publication_preflight["failure_category"]
        task_payload["pr_publication_failure_category"] = pr_publication_attempts["latest_failure_category"] or pr_publication_preflight["failure_category"]
        task_payload["publication_next_action_key"] = publication_next_action_key
        task_payload["publication_next_action"] = publication_next_action
        task_payload["pr_publication_next_action_key"] = pr_publication_next_action_key
        task_payload["pr_publication_next_action"] = pr_publication_next_action
        task_payload["publication_doctor_action_key"] = publication_doctor_action_key
        task_payload["publication_doctor_action"] = publication_doctor_action
        task_payload["pr_publication_doctor_action_key"] = pr_publication_doctor_action_key
        task_payload["pr_publication_doctor_action"] = pr_publication_doctor_action
        task_payload["publication_run_state_key"] = publication_run_state_key
        task_payload["publication_run_state"] = publication_run_state
        task_payload["pr_publication_run_state_key"] = pr_publication_run_state_key
        task_payload["pr_publication_run_state"] = pr_publication_run_state
        task_payload["publication_preflight"] = publication_preflight
        task_payload["pr_publication_preflight"] = pr_publication_preflight
        task_payload["publication_doctor"] = publication_doctor
        task_payload["pr_publication_doctor"] = pr_publication_doctor
        task_payload["latest_publication_failure"] = publication_attempts["latest_failure"]
        task_payload["latest_publication_retry_request"] = publication_attempts["latest_retry_request"]
        task_payload["latest_pr_publication_failure"] = pr_publication_attempts["latest_failure"]
        task_payload["latest_pr_publication_retry_request"] = pr_publication_attempts["latest_retry_request"]
        task_payload["publication_attempts"] = publication_attempts
        task_payload["pr_publication_attempts"] = pr_publication_attempts
        task_payload["delivery_replayed"] = delivery_replayed
        task_payload["branch_published"] = task.publication_result is not None
        task_payload["pr_published"] = task.pull_request_result is not None
        return {
            "summary": {
                "task_id": task.id,
                "state": task.state.value,
                "review_focus_key": review_focus,
                "review_focus": review_focus_detail,
                "review_focus_detail": review_focus_detail,
                "attention_flags": attention_flags,
                "needs_attention": self._task_needs_attention(task, audit_events, latest_delivery),
                "delivery_conflict_status": delivery_conflict_status,
                "publication_status": publication_status,
                "pr_publication_status": pr_publication_status,
                "publication_next_action_key": publication_next_action_key,
                "publication_next_action": publication_next_action,
                "publication_doctor_action_key": publication_doctor_action_key,
                "publication_doctor_action": publication_doctor_action,
                "publication_run_state_key": publication_run_state_key,
                "publication_run_state": publication_run_state,
                "publication_preflight_status": publication_preflight["status"],
                "publication_blocker_count": publication_preflight["blocking_count"],
                "publication_doctor_summary": publication_doctor["summary"],
                "publication_doctor_command_count": len(publication_doctor["recommended_commands"]),
                "publication_doctor_probe_failure_count": publication_doctor["live_probe_failure_count"],
                "pr_publication_next_action_key": pr_publication_next_action_key,
                "pr_publication_next_action": pr_publication_next_action,
                "pr_publication_doctor_action_key": pr_publication_doctor_action_key,
                "pr_publication_doctor_action": pr_publication_doctor_action,
                "pr_publication_run_state_key": pr_publication_run_state_key,
                "pr_publication_run_state": pr_publication_run_state,
                "pr_publication_preflight_status": pr_publication_preflight["status"],
                "pr_publication_blocker_count": pr_publication_preflight["blocking_count"],
                "pr_publication_doctor_summary": pr_publication_doctor["summary"],
                "pr_publication_doctor_command_count": len(pr_publication_doctor["recommended_commands"]),
                "pr_publication_doctor_probe_failure_count": pr_publication_doctor["live_probe_failure_count"],
                "latest_publication_failure": publication_attempts["latest_failure"],
                "latest_publication_retry_request": publication_attempts["latest_retry_request"],
                "latest_pr_publication_failure": pr_publication_attempts["latest_failure"],
                "latest_pr_publication_retry_request": pr_publication_attempts["latest_retry_request"],
                "publication_attempt_count": publication_attempts["attempt_count"],
                "publication_failure_count": publication_attempts["failure_count"],
                "publication_failure_category": publication_attempts["latest_failure_category"] or publication_preflight["failure_category"],
                "publication_retry_ready": publication_status == "failed",
                "publication_retry_request_count": publication_attempts["retry_request_count"],
                "pr_publication_attempt_count": pr_publication_attempts["attempt_count"],
                "pr_publication_failure_count": pr_publication_attempts["failure_count"],
                "pr_publication_failure_category": pr_publication_attempts["latest_failure_category"] or pr_publication_preflight["failure_category"],
                "pr_publication_retry_ready": pr_publication_status == "failed",
                "pr_publication_retry_request_count": pr_publication_attempts["retry_request_count"],
                "delivery_replayed": delivery_replayed,
                "repository": task.issue.repository,
                "issue_external_id": task.issue.external_id,
                "severity": task.issue.severity,
                "latest_review_decision": latest_review_decision,
                "has_prepared_commit": execution_payload is not None and execution_payload.get("prepared_commit") is not None,
                "prepared_commit_sha": (
                    execution_payload.get("prepared_commit", {}).get("commit_sha") if execution_payload is not None else None
                ),
                "prepared_commit_message": (
                    execution_payload.get("prepared_commit", {}).get("message") if execution_payload is not None else None
                ),
                "branch_published": task.publication_result is not None,
                "published_branch": task.publication_result.remote_branch if task.publication_result is not None else None,
                "published_commit_sha": (
                    task.publication_result.published_commit_sha if task.publication_result is not None else None
                ),
                "pr_published": task.pull_request_result is not None,
                "published_pr_url": task.pull_request_result.url if task.pull_request_result is not None else None,
                "published_pr_external_id": (
                    task.pull_request_result.external_id if task.pull_request_result is not None else None
                ),
            },
            "task": task_payload,
            "issue": task_payload["issue"],
            "plan": task_payload["plan"],
            "repository_source": task_payload.get("repository_source"),
            "delivery": delivery_payload,
            "latest_delivery": delivery_payload,
            "publication": task_payload.get("publication_result"),
            "publication_result": task_payload.get("publication_result"),
            "pull_request": task_payload.get("pull_request_result"),
            "pull_request_result": task_payload.get("pull_request_result"),
            "publication_attempts": publication_attempts,
            "pr_publication_attempts": pr_publication_attempts,
            "publication_preflight": publication_preflight,
            "pr_publication_preflight": pr_publication_preflight,
            "publication_doctor": publication_doctor,
            "pr_publication_doctor": pr_publication_doctor,
            "audit_event_count": len(audit_events),
            "latest_audit": latest_audit,
            "recent_audit": audit_events[-5:],
            "audit_summary": audit_summary,
            "latest_review_decision": latest_review_decision,
            "execution": execution_payload,
            "execution_result": execution_payload,
            "pr_draft": task_payload.get("pr_draft"),
            "review_checklist": self._build_review_checklist(task, audit_events, latest_delivery),
        }

    def list_review_queue(
        self,
        states: list[str | TaskState] | None = None,
        attention_flags: list[str] | None = None,
        needs_attention: bool | str | None = None,
        delivery_conflict_status: str | None = None,
        publication_status: str | None = None,
        pr_publication_status: str | None = None,
        publication_failure_category: str | None = None,
        pr_publication_failure_category: str | None = None,
        publication_next_action: str | None = None,
        pr_publication_next_action: str | None = None,
        publication_doctor_action: str | None = None,
        pr_publication_doctor_action: str | None = None,
        publication_run_state: str | None = None,
        pr_publication_run_state: str | None = None,
        replayed_only: bool | str | None = None,
        repository: str | None = None,
        severity: str | None = None,
    ) -> list[dict]:
        return self.review_queue(
            states,
            attention_flags=attention_flags,
            needs_attention=needs_attention,
            delivery_conflict_status=delivery_conflict_status,
            publication_status=publication_status,
            pr_publication_status=pr_publication_status,
            publication_failure_category=publication_failure_category,
            pr_publication_failure_category=pr_publication_failure_category,
            publication_next_action=publication_next_action,
            pr_publication_next_action=pr_publication_next_action,
            publication_doctor_action=publication_doctor_action,
            pr_publication_doctor_action=pr_publication_doctor_action,
            publication_run_state=publication_run_state,
            pr_publication_run_state=pr_publication_run_state,
            replayed_only=replayed_only,
            repository=repository,
            severity=severity,
        )

    def get_review_packet(self, task_id: str) -> dict:
        return self.review_packet(task_id)

    def demo(self, issue_path: str | Path) -> PatchTask:
        task = self.create_task_from_issue_file(issue_path)
        task = self.approve_task(task.id)
        task = self.execute_task(task.id)
        if task.state == TaskState.PR_READY:
            task = self.complete_task(task.id)
        return task

    def _resolve_issue_repository_source(self, issue: IssueRef) -> tuple[IssueRef, RepositorySource | None]:
        if issue.repository_clone_url or issue.local_repository_path:
            return issue, None
        if not self.repository_sources.exists(issue.repository):
            return issue, None
        source = self.repository_sources.load(issue.repository)
        clone_url = source.repository_clone_url
        if clone_url is None and source.clone_url_template:
            clone_url = self._render_clone_url_template(issue.repository, source.clone_url_template)
        hydrated_issue = replace(
            issue,
            repository_clone_url=clone_url,
            local_repository_path=source.local_repository_path,
            repository_ref=issue.repository_ref or source.repository_ref,
        )
        return hydrated_issue, source

    def _create_task_from_github_webhook(
        self,
        issue: IssueRef,
        webhook: GitHubWebhookContext,
        actor: str,
    ) -> PatchTask:
        audit_actor = webhook.sender_login or actor
        duplicate_task = self._handle_existing_delivery(issue, webhook, audit_actor)
        if duplicate_task is not None:
            return duplicate_task

        task = self.create_from_issue(
            issue,
            actor=audit_actor,
            pre_plan_events=[("task.webhook_received", self._format_webhook_detail(webhook))],
        )
        self._record_delivery(task, issue, webhook)
        return task

    def _handle_existing_delivery(
        self,
        issue: IssueRef,
        webhook: GitHubWebhookContext,
        actor: str,
    ) -> PatchTask | None:
        if not webhook.delivery_id or not self.delivery_store.exists(webhook.delivery_id):
            return None

        record = self.delivery_store.load(webhook.delivery_id)
        conflict_detail = self._build_delivery_conflict_detail(record, issue, webhook)
        if conflict_detail is not None:
            record.record_conflict(conflict_detail)
            self.delivery_store.save(record)
            if record.task_id and self.store.exists(record.task_id):
                task = self.store.load(record.task_id)
                self.audit.record(task, actor, "task.webhook_delivery_conflict", conflict_detail)
                self.store.save(task)
            raise ValueError(f"GitHub delivery '{record.delivery_id}' is already registered for a different event payload.")

        record.touch()
        if webhook.sender_login and not record.sender_login:
            record.sender_login = webhook.sender_login
        record.signature_verified = record.signature_verified or webhook.signature_verified
        self.delivery_store.save(record)

        if record.task_id and self.store.exists(record.task_id):
            task = self.store.load(record.task_id)
            self.audit.record(
                task,
                actor,
                "task.webhook_redelivered",
                self._format_webhook_redelivery_detail(record, webhook),
            )
            self.store.save(task)
            return task
        return None

    def _record_delivery(self, task: PatchTask, issue: IssueRef, webhook: GitHubWebhookContext) -> None:
        if not webhook.delivery_id:
            return
        record = GitHubDeliveryRecord(
            delivery_id=webhook.delivery_id,
            event_name=webhook.event_name,
            action=webhook.action,
            repository=issue.repository,
            issue_external_id=issue.external_id,
            task_id=task.id,
            sender_login=webhook.sender_login,
            signature_verified=webhook.signature_verified,
        )
        self.delivery_store.save(record)
        self.audit.record(
            task,
            webhook.sender_login or "system",
            "task.webhook_delivery_recorded",
            self._format_delivery_record_detail(record),
        )
        self.store.save(task)

    def _normalize_review_states(self, states: list[str | TaskState] | None) -> tuple[TaskState, ...]:
        if not states:
            return REVIEW_QUEUE_DEFAULT_STATES
        normalized: list[TaskState] = []
        for state in states:
            if isinstance(state, TaskState):
                candidate = state
            else:
                try:
                    candidate = TaskState(str(state))
                except ValueError as exc:
                    allowed = ", ".join(item.value for item in TaskState)
                    raise ValueError(f"Unsupported review state '{state}'. Allowed values: {allowed}.") from exc
            if candidate not in normalized:
                normalized.append(candidate)
        return tuple(normalized)

    def _normalize_attention_flags(self, attention_flags: list[str] | None) -> tuple[str, ...]:
        if not attention_flags:
            return ()
        normalized: list[str] = []
        for flag in attention_flags:
            candidate = str(flag).strip()
            if not candidate:
                continue
            if candidate not in REVIEW_QUEUE_FILTERABLE_ATTENTION_FLAGS:
                allowed = ", ".join(REVIEW_QUEUE_FILTERABLE_ATTENTION_FLAGS)
                raise ValueError(f"Unsupported attention flag '{flag}'. Allowed values: {allowed}.")
            if candidate not in normalized:
                normalized.append(candidate)
        return tuple(normalized)

    def _normalize_optional_bool_filter(self, value: bool | str | None, name: str) -> bool | None:
        if value is None:
            return None
        if isinstance(value, bool):
            return value
        candidate = str(value).strip().lower()
        if not candidate:
            return None
        if candidate in BOOLEAN_FILTER_TRUE_VALUES:
            return True
        if candidate in BOOLEAN_FILTER_FALSE_VALUES:
            return False
        raise ValueError(f"Unsupported {name} filter '{value}'. Use true/false, yes/no, or 1/0.")

    def _normalize_delivery_conflict_status(self, status: str | None) -> str | None:
        if status is None:
            return None
        candidate = str(status).strip().lower()
        if not candidate:
            return None
        if candidate not in REVIEW_QUEUE_DELIVERY_CONFLICT_STATUSES:
            allowed = ", ".join(REVIEW_QUEUE_DELIVERY_CONFLICT_STATUSES)
            raise ValueError(f"Unsupported delivery_conflict_status '{status}'. Allowed values: {allowed}.")
        return candidate

    def _normalize_publication_status(self, status: str | None, name: str) -> str | None:
        if status is None:
            return None
        candidate = str(status).strip().lower()
        if not candidate:
            return None
        if candidate not in REVIEW_QUEUE_PUBLICATION_STATUSES:
            allowed = ", ".join(REVIEW_QUEUE_PUBLICATION_STATUSES)
            raise ValueError(f"Unsupported {name} '{status}'. Allowed values: {allowed}.")
        return candidate

    def _normalize_publication_failure_category(self, category: str | None, name: str) -> str | None:
        if category is None:
            return None
        candidate = str(category).strip().lower()
        if not candidate:
            return None
        if candidate not in REVIEW_QUEUE_PUBLICATION_FAILURE_CATEGORIES:
            allowed = ", ".join(REVIEW_QUEUE_PUBLICATION_FAILURE_CATEGORIES)
            raise ValueError(f"Unsupported {name} '{category}'. Allowed values: {allowed}.")
        return candidate

    def _normalize_publication_next_action(self, action: str | None, name: str) -> str | None:
        if action is None:
            return None
        candidate = str(action).strip().lower()
        if not candidate:
            return None
        if candidate not in REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS:
            allowed = ", ".join(REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS)
            raise ValueError(f"Unsupported {name} '{action}'. Allowed values: {allowed}.")
        return candidate

    def _normalize_publication_run_state(self, state: str | None, name: str) -> str | None:
        if state is None:
            return None
        candidate = str(state).strip().lower()
        if not candidate:
            return None
        if candidate not in REVIEW_QUEUE_PUBLICATION_RUN_STATES:
            allowed = ", ".join(REVIEW_QUEUE_PUBLICATION_RUN_STATES)
            raise ValueError(f"Unsupported {name} '{state}'. Allowed values: {allowed}.")
        return candidate

    def _review_queue_item_matches_filters(
        self,
        item: dict,
        required_attention_flags: tuple[str, ...],
        needs_attention: bool | None,
        delivery_conflict_status: str | None,
        publication_status: str | None,
        pr_publication_status: str | None,
        publication_failure_category: str | None,
        pr_publication_failure_category: str | None,
        publication_next_action: str | None,
        pr_publication_next_action: str | None,
        publication_doctor_action: str | None,
        pr_publication_doctor_action: str | None,
        publication_run_state: str | None,
        pr_publication_run_state: str | None,
        replayed_only: bool | None,
        repository: str | None,
        severity: str | None,
    ) -> bool:
        item_flags = set(item["attention_flags"])
        if required_attention_flags and not set(required_attention_flags).issubset(item_flags):
            return False
        if needs_attention is not None and item["needs_attention"] is not needs_attention:
            return False
        if delivery_conflict_status == "any" and item["delivery_conflict_status"] == "none":
            return False
        if delivery_conflict_status in {"pending", "acknowledged", "none"} and item["delivery_conflict_status"] != delivery_conflict_status:
            return False
        if publication_status == "any" and item["publication_status"] == "none":
            return False
        if publication_status in {"pending", "failed", "published", "none"} and item["publication_status"] != publication_status:
            return False
        if pr_publication_status == "any" and item["pr_publication_status"] == "none":
            return False
        if pr_publication_status in {"pending", "failed", "published", "none"} and item["pr_publication_status"] != pr_publication_status:
            return False
        if publication_failure_category == "any" and item["publication_failure_category"] is None:
            return False
        if publication_failure_category == "none" and item["publication_failure_category"] is not None:
            return False
        if publication_failure_category not in {None, "any", "none"} and item["publication_failure_category"] != publication_failure_category:
            return False
        if pr_publication_failure_category == "any" and item["pr_publication_failure_category"] is None:
            return False
        if pr_publication_failure_category == "none" and item["pr_publication_failure_category"] is not None:
            return False
        if pr_publication_failure_category not in {None, "any", "none"} and item["pr_publication_failure_category"] != pr_publication_failure_category:
            return False
        if publication_next_action == "any" and item["publication_next_action_key"] == "none":
            return False
        if publication_next_action not in {None, "any"} and item["publication_next_action_key"] != publication_next_action:
            return False
        if pr_publication_next_action == "any" and item["pr_publication_next_action_key"] == "none":
            return False
        if pr_publication_next_action not in {None, "any"} and item["pr_publication_next_action_key"] != pr_publication_next_action:
            return False
        if publication_doctor_action == "any" and item["publication_doctor_action_key"] == "none":
            return False
        if publication_doctor_action not in {None, "any"} and item["publication_doctor_action_key"] != publication_doctor_action:
            return False
        if pr_publication_doctor_action == "any" and item["pr_publication_doctor_action_key"] == "none":
            return False
        if pr_publication_doctor_action not in {None, "any"} and item["pr_publication_doctor_action_key"] != pr_publication_doctor_action:
            return False
        if publication_run_state == "any" and item["publication_run_state_key"] == "none":
            return False
        if publication_run_state not in {None, "any"} and item["publication_run_state_key"] != publication_run_state:
            return False
        if pr_publication_run_state == "any" and item["pr_publication_run_state_key"] == "none":
            return False
        if pr_publication_run_state not in {None, "any"} and item["pr_publication_run_state_key"] != pr_publication_run_state:
            return False
        if replayed_only is not None and item["delivery_replayed"] is not replayed_only:
            return False
        if repository is not None and item["repository"].lower() != repository:
            return False
        if severity is not None and item["severity"].lower() != severity:
            return False
        return True

    def _latest_delivery_records_by_task_id(self) -> dict[str, GitHubDeliveryRecord]:
        latest: dict[str, GitHubDeliveryRecord] = {}
        for record in self.list_delivery_records():
            if not record.task_id:
                continue
            current = latest.get(record.task_id)
            if current is None or record.last_seen_at >= current.last_seen_at:
                latest[record.task_id] = record
        return latest

    def _build_review_queue_item(
        self,
        task: PatchTask,
        audit_events: list[dict],
        latest_delivery: GitHubDeliveryRecord | None,
    ) -> dict:
        latest_audit = audit_events[-1] if audit_events else None
        review_focus = self._review_focus(task)
        review_focus_detail = self._review_focus_detail(task, audit_events, latest_audit, latest_delivery)
        attention_flags = self._build_attention_flags(task, audit_events, latest_delivery)
        needs_attention = self._task_needs_attention(task, audit_events, latest_delivery)
        delivery_conflict_status = self._delivery_conflict_status(latest_delivery)
        publication_status = self._publication_status(task, audit_events)
        pr_publication_status = self._pr_publication_status(task, audit_events)
        delivery_replayed = self._delivery_replayed(latest_delivery)
        publication_attempts = self._build_publication_attempt_summary(audit_events)
        pr_publication_attempts = self._build_pr_publication_attempt_summary(audit_events)
        publication_preflight = self._build_publication_preflight(
            task,
            audit_events,
            publication_attempts=publication_attempts,
        )
        pr_publication_preflight = self._build_pr_publication_preflight(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
        )
        publication_doctor = self._build_publication_doctor(
            task,
            audit_events,
            publication_attempts=publication_attempts,
            preflight=publication_preflight,
        )
        pr_publication_doctor = self._build_pr_publication_doctor(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
            preflight=pr_publication_preflight,
        )
        publication_next_action_key = publication_preflight["next_action_key"]
        publication_next_action = publication_preflight["next_action"]
        pr_publication_next_action_key = pr_publication_preflight["next_action_key"]
        pr_publication_next_action = pr_publication_preflight["next_action"]
        publication_doctor_action_key = publication_doctor["doctor_action_key"]
        publication_doctor_action = publication_doctor["doctor_action"]
        pr_publication_doctor_action_key = pr_publication_doctor["doctor_action_key"]
        pr_publication_doctor_action = pr_publication_doctor["doctor_action"]
        publication_run_state_key = publication_doctor["run_state_key"]
        publication_run_state = publication_doctor["run_state"]
        pr_publication_run_state_key = pr_publication_doctor["run_state_key"]
        pr_publication_run_state = pr_publication_doctor["run_state"]
        return {
            "task_id": task.id,
            "state": task.state.value,
            "review_focus_key": review_focus,
            "review_focus": review_focus_detail,
            "review_focus_detail": review_focus_detail,
            "attention_flags": attention_flags,
            "needs_attention": needs_attention,
            "delivery_conflict_status": delivery_conflict_status,
            "delivery_replayed": delivery_replayed,
            "repository": task.issue.repository,
            "issue_external_id": task.issue.external_id,
            "issue_title": task.issue.title,
            "severity": task.issue.severity,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
            "plan_step_count": len(task.plan),
            "patch_strategy": task.execution_result.patch_strategy if task.execution_result is not None else None,
            "changed_files": task.execution_result.changed_files if task.execution_result is not None else [],
            "has_pr_draft": task.pr_draft is not None,
            "has_prepared_commit": task.execution_result is not None and task.execution_result.prepared_commit is not None,
            "branch_published": task.publication_result is not None,
            "publication_status": publication_status,
            "publication_attempt_count": publication_attempts["attempt_count"],
            "publication_failure_count": publication_attempts["failure_count"],
            "publication_failure_category": publication_attempts["latest_failure_category"] or publication_preflight["failure_category"],
            "publication_next_action_key": publication_next_action_key,
            "publication_next_action": publication_next_action,
            "publication_doctor_action_key": publication_doctor_action_key,
            "publication_doctor_action": publication_doctor_action,
            "publication_run_state_key": publication_run_state_key,
            "publication_run_state": publication_run_state,
            "publication_preflight_status": publication_preflight["status"],
            "publication_blocker_count": publication_preflight["blocking_count"],
            "publication_doctor_probe_failure_count": publication_doctor["live_probe_failure_count"],
            "publication_retry_ready": publication_status == "failed",
            "publication_retry_request_count": publication_attempts["retry_request_count"],
            "latest_publication_retry_request": publication_attempts["latest_retry_request"],
            "published_branch": task.publication_result.remote_branch if task.publication_result is not None else None,
            "published_commit_sha": (
                task.publication_result.published_commit_sha if task.publication_result is not None else None
            ),
            "pr_published": task.pull_request_result is not None,
            "pr_publication_status": pr_publication_status,
            "pr_publication_attempt_count": pr_publication_attempts["attempt_count"],
            "pr_publication_failure_count": pr_publication_attempts["failure_count"],
            "pr_publication_failure_category": pr_publication_attempts["latest_failure_category"] or pr_publication_preflight["failure_category"],
            "pr_publication_next_action_key": pr_publication_next_action_key,
            "pr_publication_next_action": pr_publication_next_action,
            "pr_publication_doctor_action_key": pr_publication_doctor_action_key,
            "pr_publication_doctor_action": pr_publication_doctor_action,
            "pr_publication_run_state_key": pr_publication_run_state_key,
            "pr_publication_run_state": pr_publication_run_state,
            "pr_publication_preflight_status": pr_publication_preflight["status"],
            "pr_publication_blocker_count": pr_publication_preflight["blocking_count"],
            "pr_publication_doctor_probe_failure_count": pr_publication_doctor["live_probe_failure_count"],
            "pr_publication_retry_ready": pr_publication_status == "failed",
            "pr_publication_retry_request_count": pr_publication_attempts["retry_request_count"],
            "latest_pr_publication_retry_request": pr_publication_attempts["latest_retry_request"],
            "published_pr_url": task.pull_request_result.url if task.pull_request_result is not None else None,
            "published_pr_external_id": (
                task.pull_request_result.external_id if task.pull_request_result is not None else None
            ),
            "prepared_commit_sha": (
                task.execution_result.prepared_commit.commit_sha
                if task.execution_result is not None and task.execution_result.prepared_commit is not None
                else None
            ),
            "prepared_commit_message": (
                task.execution_result.prepared_commit.message
                if task.execution_result is not None and task.execution_result.prepared_commit is not None
                else None
            ),
            "delivery_id": latest_delivery.delivery_id if latest_delivery is not None else None,
            "delivery_attempt_count": latest_delivery.attempt_count if latest_delivery is not None else 0,
            "delivery_conflict_count": latest_delivery.conflict_count if latest_delivery is not None else 0,
            "delivery_conflict_acknowledged_at": latest_delivery.conflict_acknowledged_at if latest_delivery is not None else None,
            "delivery_conflict_acknowledged_by": latest_delivery.conflict_acknowledged_by if latest_delivery is not None else None,
            "latest_review_decision": self._extract_latest_review_decision(audit_events),
            "latest_audit_action": latest_audit["action"] if latest_audit is not None else None,
            "latest_audit": latest_audit,
            "latest_publication_failure": publication_attempts["latest_failure"],
            "latest_pr_publication_failure": pr_publication_attempts["latest_failure"],
            "latest_delivery": latest_delivery.to_dict() if latest_delivery is not None else None,
        }

    def _build_audit_summary(self, audit_events: list[dict]) -> dict:
        action_counts: dict[str, int] = {}
        for event in audit_events:
            action = event["action"]
            action_counts[action] = action_counts.get(action, 0) + 1
        publication_attempts = self._build_publication_attempt_summary(audit_events)
        pr_publication_attempts = self._build_pr_publication_attempt_summary(audit_events)
        return {
            "event_count": len(audit_events),
            "latest_event": audit_events[-1] if audit_events else None,
            "recent_events": audit_events[-5:],
            "action_counts": action_counts,
            "has_delivery_conflict": any(event["action"] == "task.webhook_delivery_conflict" for event in audit_events),
            "latest_review_decision": self._extract_latest_review_decision(audit_events),
            "latest_publication_failure": publication_attempts["latest_failure"],
            "latest_pr_publication_failure": pr_publication_attempts["latest_failure"],
            "publication_attempts": publication_attempts,
            "pr_publication_attempts": pr_publication_attempts,
        }

    def _review_focus(self, task: PatchTask) -> str:
        if task.state == TaskState.WAITING_FOR_APPROVAL:
            return "approval"
        if task.state == TaskState.PR_READY:
            return "pr_review"
        if task.state == TaskState.REJECTED:
            return "rejected"
        if task.state == TaskState.FAILED:
            return "failure_triage"
        return task.state.value

    def _review_focus_detail(
        self,
        task: PatchTask,
        audit_events: list[dict],
        latest_audit: dict | None,
        latest_delivery: GitHubDeliveryRecord | None,
    ) -> str:
        publication_status = self._publication_status(task, audit_events)
        pr_publication_status = self._pr_publication_status(task, audit_events)
        publication_attempts = self._build_publication_attempt_summary(audit_events)
        pr_publication_attempts = self._build_pr_publication_attempt_summary(audit_events)
        publication_preflight = self._build_publication_preflight(
            task,
            audit_events,
            publication_attempts=publication_attempts,
        )
        pr_publication_preflight = self._build_pr_publication_preflight(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
        )
        publication_next_action_key = publication_preflight["next_action_key"]
        publication_next_action = publication_preflight["next_action"]
        pr_publication_next_action_key = pr_publication_preflight["next_action_key"]
        pr_publication_next_action = pr_publication_preflight["next_action"]
        publication_doctor = self._build_publication_doctor(
            task,
            audit_events,
            publication_attempts=publication_attempts,
            preflight=publication_preflight,
        )
        pr_publication_doctor = self._build_pr_publication_doctor(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
            preflight=pr_publication_preflight,
        )
        publication_doctor_action_key = publication_doctor["doctor_action_key"]
        publication_doctor_action = publication_doctor["doctor_action"]
        pr_publication_doctor_action_key = pr_publication_doctor["doctor_action_key"]
        pr_publication_doctor_action = pr_publication_doctor["doctor_action"]
        latest_publication_failure = self._latest_audit_event(audit_events, "task.publish_failed")
        latest_pr_publication_failure = self._latest_audit_event(audit_events, "task.pr_publish_failed")
        if task.state == TaskState.WAITING_FOR_APPROVAL:
            detail = f"Awaiting approval for {len(task.plan)} planned step(s)."
            if latest_audit and latest_audit.get("action") == "task.resubmitted" and latest_audit.get("detail"):
                detail += f" {latest_audit['detail']}"
        elif task.state == TaskState.PR_READY:
            if pr_publication_status == "failed" and latest_pr_publication_failure is not None:
                detail = (
                    "Validation passed and the branch was published, but pull request publication failed. "
                    f"{latest_pr_publication_failure['detail']}"
                )
            elif publication_status == "failed" and latest_publication_failure is not None:
                detail = (
                    "Validation passed and a local commit was prepared, but branch publication failed. "
                    f"{latest_publication_failure['detail']}"
                )
            elif task.pull_request_result is not None:
                detail = (
                    "Validation passed, the branch was published, and the pull request publication is ready for review. "
                    f"PR '{task.pull_request_result.external_id}' is available at {task.pull_request_result.url}."
                )
            elif task.publication_result is not None:
                detail = (
                    "Validation passed, the prepared branch was published, and the PR draft is ready for review. "
                    f"Branch '{task.publication_result.remote_branch}' now points at {task.publication_result.published_commit_sha[:12]}."
                )
            elif task.execution_result is not None and task.execution_result.prepared_commit is not None:
                detail = (
                    "Validation passed, a local commit was prepared, and the PR draft is ready for review. "
                    f"Commit {task.execution_result.prepared_commit.commit_sha[:12]} is ready for handoff."
                )
            else:
                detail = "Validation passed and PR draft is ready for review."
        elif task.state == TaskState.REJECTED:
            if latest_audit and latest_audit.get("detail"):
                detail = latest_audit["detail"]
            else:
                detail = "Task was rejected during review."
        elif task.state == TaskState.FAILED:
            if latest_audit and latest_audit.get("detail"):
                detail = f"Execution failed: {latest_audit['detail']}"
            else:
                detail = "Task failed and needs operator attention."
        else:
            detail = f"Task is in state '{task.state.value}'."

        if task.state == TaskState.PR_READY:
            if publication_doctor_action_key != "none" and publication_status in {"pending", "failed"}:
                detail += f" Next action: {publication_doctor_action}"
            elif pr_publication_doctor_action_key != "none" and pr_publication_status in {"pending", "failed"}:
                detail += f" Next action: {pr_publication_doctor_action}"

        if latest_delivery is not None and latest_delivery.conflict_count > 0:
            if latest_delivery.conflict_acknowledged_at:
                detail += f" Delivery conflicts acknowledged by '{latest_delivery.conflict_acknowledged_by}'."
            else:
                detail += f" Delivery conflicts: {latest_delivery.conflict_count}."
        elif latest_delivery is not None and latest_delivery.attempt_count > 1:
            detail += f" Delivery attempts: {latest_delivery.attempt_count}."
        return detail

    def _build_attention_flags(
        self,
        task: PatchTask,
        audit_events: list[dict],
        latest_delivery: GitHubDeliveryRecord | None,
    ) -> list[str]:
        flags: list[str] = []
        publication_status = self._publication_status(task, audit_events)
        pr_publication_status = self._pr_publication_status(task, audit_events)
        if task.state == TaskState.WAITING_FOR_APPROVAL:
            flags.append("awaiting_approval")
        if task.state == TaskState.PR_READY:
            flags.append("pr_ready")
        if task.state == TaskState.REJECTED:
            flags.append("review_rejected")
        if task.state == TaskState.FAILED:
            flags.append("execution_failed")
        if task.pr_draft is not None:
            flags.append("pr_draft_available")
        if task.execution_result is not None and task.execution_result.prepared_commit is not None:
            flags.append("commit_prepared")
            if publication_status == "failed":
                flags.append("publication_failed")
            elif publication_status == "pending":
                flags.append("publication_pending")
        if task.publication_result is not None:
            flags.append("branch_published")
            if pr_publication_status == "failed":
                flags.append("pr_publication_failed")
            elif pr_publication_status == "pending":
                flags.append("pr_publication_pending")
        if task.pull_request_result is not None:
            flags.append("pr_published")
        if latest_delivery is not None and latest_delivery.attempt_count > 1:
            flags.append("delivery_replayed")
        if latest_delivery is not None and latest_delivery.conflict_count > 0:
            flags.append("delivery_conflict")
            if latest_delivery.conflict_acknowledged_at:
                flags.append("delivery_conflict_acknowledged")
        return flags

    def _build_review_checklist(
        self,
        task: PatchTask,
        audit_events: list[dict],
        latest_delivery: GitHubDeliveryRecord | None,
    ) -> list[str]:
        publication_status = self._publication_status(task, audit_events)
        pr_publication_status = self._pr_publication_status(task, audit_events)
        publication_attempts = self._build_publication_attempt_summary(audit_events)
        pr_publication_attempts = self._build_pr_publication_attempt_summary(audit_events)
        checklist = [
            "Review the proposed diff and changed files.",
            "Confirm repository provenance and branch preparation details.",
        ]
        if latest_delivery is not None:
            checklist.append("Verify GitHub delivery metadata, replay attempts, and conflict counts.")
            if latest_delivery.conflict_count > 0 and not latest_delivery.conflict_acknowledged_at:
                checklist.append("Acknowledge or investigate the recorded delivery conflict before trusting automation.")
            if latest_delivery.conflict_acknowledged_at:
                checklist.append("Confirm the latest delivery conflict acknowledgement note still matches the current conflict.")
        if task.state == TaskState.WAITING_FOR_APPROVAL:
            checklist.append("Confirm the repair plan is acceptable before approval.")
        if task.state == TaskState.PR_READY:
            checklist.append("Validate the PR draft title, body, and branch naming before handoff.")
            if publication_attempts["attempt_count"] > 0:
                checklist.append(
                    f"Review branch publication history: {publication_attempts['attempt_count']} attempt(s), {publication_attempts['failure_count']} failure(s)."
                )
            if pr_publication_attempts["attempt_count"] > 0:
                checklist.append(
                    f"Review PR publication history: {pr_publication_attempts['attempt_count']} attempt(s), {pr_publication_attempts['failure_count']} failure(s)."
                )
            if task.execution_result is not None and task.execution_result.prepared_commit is not None:
                checklist.append("Confirm the prepared commit SHA, message, and clean post-commit status before push/PR handoff.")
                if publication_status == "failed":
                    checklist.append("Inspect the latest branch publication failure detail and retry publish only after fixing the target or credentials.")
                    publication_category = publication_attempts["latest_failure_category"]
                    if publication_category == "credential_missing":
                        checklist.append("Populate the configured publication credential env var before retrying branch publication.")
                    elif publication_category in {"target_missing", "target_invalid"}:
                        checklist.append("Fix the repository publication target configuration before retrying branch publication.")
                    elif publication_category == "tool_missing":
                        checklist.append("Ensure git is installed and available on PATH before retrying branch publication.")
                    elif publication_category == "provider_error":
                        checklist.append("Inspect the remote push error and repository permissions before retrying branch publication.")
                elif publication_status == "pending":
                    checklist.append("Confirm the publication target or publish the prepared branch before PR handoff.")
            if task.publication_result is not None:
                checklist.append("Confirm the published remote branch and commit SHA before PR creation.")
                if pr_publication_status == "failed":
                    checklist.append("Inspect the latest PR publication failure detail and retry PR publication only after fixing provider settings or credentials.")
                    pr_category = pr_publication_attempts["latest_failure_category"]
                    if pr_category == "credential_missing":
                        checklist.append("Populate the configured PR publication credential env var before retrying PR publication.")
                    elif pr_category == "tool_missing":
                        checklist.append("Ensure GitHub CLI is installed and authenticated before retrying PR publication.")
                    elif pr_category in {"provider_error", "provider_response"}:
                        checklist.append("Inspect GitHub CLI output and repository permissions before retrying PR publication.")
                elif pr_publication_status == "pending":
                    checklist.append("Confirm the PR publication target or publish the PR before final handoff.")
            if task.pull_request_result is not None:
                checklist.append("Confirm the published PR URL, external id, and base/head branches before completion.")
        if task.state == TaskState.REJECTED:
            checklist.append("Inspect the rejection reason and decide whether to create a follow-up task or revise the plan offline.")
        if task.state == TaskState.FAILED:
            checklist.append("Triage the failure reason and decide whether to retry or replan.")
        return checklist

    def _task_needs_attention(
        self,
        task: PatchTask,
        audit_events: list[dict],
        latest_delivery: GitHubDeliveryRecord | None,
    ) -> bool:
        if task.state in {TaskState.FAILED, TaskState.REJECTED}:
            return True
        if self._publication_status(task, audit_events) == "failed":
            return True
        if self._pr_publication_status(task, audit_events) == "failed":
            return True
        if latest_delivery is not None and latest_delivery.conflict_count > 0:
            return latest_delivery.conflict_acknowledged_at is None
        return False

    def _delivery_conflict_status(self, latest_delivery: GitHubDeliveryRecord | None) -> str:
        if latest_delivery is None or latest_delivery.conflict_count <= 0:
            return "none"
        if latest_delivery.conflict_acknowledged_at:
            return "acknowledged"
        return "pending"

    def _publication_status(self, task: PatchTask, audit_events: list[dict]) -> str:
        if task.publication_result is not None:
            return "published"
        if (
            task.execution_result is not None
            and task.execution_result.prepared_commit is not None
            and self._latest_audit_event(audit_events, "task.publish_failed") is not None
        ):
            return "failed"
        if task.execution_result is not None and task.execution_result.prepared_commit is not None:
            return "pending"
        return "none"

    def _pr_publication_status(self, task: PatchTask, audit_events: list[dict]) -> str:
        if task.pull_request_result is not None:
            return "published"
        if task.publication_result is not None and self._latest_audit_event(audit_events, "task.pr_publish_failed") is not None:
            return "failed"
        if task.publication_result is not None:
            return "pending"
        return "none"

    def _delivery_replayed(self, latest_delivery: GitHubDeliveryRecord | None) -> bool:
        return latest_delivery is not None and latest_delivery.attempt_count > 1

    def _review_state_sort_key(self, state: str) -> int:
        order = {item.value: index for index, item in enumerate(REVIEW_QUEUE_DEFAULT_STATES)}
        return order.get(state, len(order))

    def _extract_latest_review_decision(self, audit_events: list[dict]) -> dict | None:
        for event in reversed(audit_events):
            if event["action"] in {"task.approved", "task.rejected", "task.resubmitted", "task.completed"}:
                return {
                    "action": event["action"],
                    "actor": event["actor"],
                    "timestamp": event["timestamp"],
                    "detail": event["detail"],
                }
        return None

    def _latest_audit_event(self, audit_events: list[dict], *actions: str) -> dict | None:
        if not actions:
            return None
        wanted = set(actions)
        for event in reversed(audit_events):
            if event["action"] in wanted:
                return event
        return None

    def _build_publication_attempt_summary(self, audit_events: list[dict]) -> dict:
        return self._build_attempt_summary(
            audit_events,
            success_action="task.published",
            failure_action="task.publish_failed",
            retry_request_action="task.publish_retry_requested",
            classifier=self._classify_branch_publication_failure,
        )

    def _build_pr_publication_attempt_summary(self, audit_events: list[dict]) -> dict:
        return self._build_attempt_summary(
            audit_events,
            success_action="task.pr_published",
            failure_action="task.pr_publish_failed",
            retry_request_action="task.pr_publish_retry_requested",
            classifier=self._classify_pr_publication_failure,
        )

    def _build_attempt_summary(
        self,
        audit_events: list[dict],
        *,
        success_action: str,
        failure_action: str,
        retry_request_action: str,
        classifier,
    ) -> dict:
        attempts = [event for event in audit_events if event["action"] in {success_action, failure_action}]
        failures = [event for event in attempts if event["action"] == failure_action]
        successes = [event for event in attempts if event["action"] == success_action]
        retry_requests = [event for event in audit_events if event["action"] == retry_request_action]
        latest_failure = failures[-1] if failures else None
        latest_success = successes[-1] if successes else None
        latest_attempt = attempts[-1] if attempts else None
        latest_retry_request = retry_requests[-1] if retry_requests else None
        return {
            "attempt_count": len(attempts),
            "success_count": len(successes),
            "failure_count": len(failures),
            "retry_request_count": len(retry_requests),
            "latest_attempt": latest_attempt,
            "latest_failure": latest_failure,
            "latest_success": latest_success,
            "latest_retry_request": latest_retry_request,
            "latest_failure_category": classifier(latest_failure["detail"]) if latest_failure is not None else None,
        }

    def _build_publication_preflight(
        self,
        task: PatchTask,
        audit_events: list[dict],
        publication_attempts: dict | None = None,
    ) -> dict:
        publication_status = self._publication_status(task, audit_events)
        publication_attempts = publication_attempts or self._build_publication_attempt_summary(audit_events)
        if task.publication_result is not None:
            next_action_key, next_action = self._derive_publication_next_action(publication_status, publication_attempts)
            return {
                "kind": "branch_publication",
                "status": "published",
                "can_publish": False,
                "summary": (
                    f"Branch '{task.publication_result.remote_branch}' is already published to "
                    f"{task.publication_result.remote_url}."
                ),
                "target": task.publication_result.remote_url,
                "branch_name": task.publication_result.remote_branch,
                "prepared_commit_sha": task.publication_result.published_commit_sha,
                "failure_category": None,
                "next_action_key": next_action_key,
                "next_action": next_action,
                "blocking_checks": [],
                "blocking_count": 0,
                "checks": [],
            }

        checks: list[dict] = []
        blocking_category: str | None = None
        blocking_detail: str | None = None
        remote_url: str | None = None
        credential_env_var: str | None = None
        require_credential = False
        credential_present = False
        prepared_branch_name = task.execution_result.prepared_branch_name if task.execution_result is not None else None
        prepared_commit_sha = (
            task.execution_result.prepared_commit.commit_sha
            if task.execution_result is not None and task.execution_result.prepared_commit is not None
            else None
        )
        prepared_repository_path = (
            Path(task.execution_result.prepared_repository_path)
            if task.execution_result is not None and task.execution_result.prepared_repository_path
            else None
        )

        def add_check(key: str, label: str, passed: bool, detail: str, category: str | None = None) -> None:
            nonlocal blocking_category, blocking_detail
            status = "pass" if passed else "fail"
            entry = {
                "key": key,
                "label": label,
                "status": status,
                "detail": detail,
                "category": None if passed else (category or "unknown"),
            }
            checks.append(entry)
            if not passed and blocking_category is None:
                blocking_category = entry["category"]
                blocking_detail = detail

        add_check(
            "task_state",
            "Task is PR-ready",
            task.state == TaskState.PR_READY,
            "Task is PR-ready for branch publication." if task.state == TaskState.PR_READY else "Task must be PR-ready before branch publication.",
            "task_not_ready",
        )
        add_check(
            "prepared_commit",
            "Prepared commit exists",
            prepared_commit_sha is not None,
            (
                f"Prepared commit {prepared_commit_sha[:12]} is available for publication."
                if prepared_commit_sha is not None
                else "Task does not have a prepared commit to publish."
            ),
            "task_not_ready",
        )
        add_check(
            "prepared_repository",
            "Prepared repository path exists",
            prepared_repository_path is not None and prepared_repository_path.exists(),
            (
                f"Prepared repository path '{prepared_repository_path}' is available."
                if prepared_repository_path is not None and prepared_repository_path.exists()
                else "Task does not have a prepared repository path or branch to publish."
            ),
            "task_not_ready",
        )
        add_check(
            "prepared_branch",
            "Prepared branch name exists",
            bool(prepared_branch_name),
            (
                f"Prepared branch '{prepared_branch_name}' is available for publication."
                if prepared_branch_name
                else "Task does not have a prepared repository path or branch to publish."
            ),
            "task_not_ready",
        )
        add_check(
            "repository_source",
            "Registered repository source exists",
            task.repository_source is not None,
            (
                f"Repository source '{task.repository_source.repository}' is configured for publication."
                if task.repository_source is not None
                else "Branch publication requires a registered repository source."
            ),
            "task_not_ready",
        )

        if task.repository_source is not None:
            add_check(
                "branch_policy",
                "Branch publication is enabled",
                task.repository_source.allow_branch_push,
                (
                    f"Repository source '{task.issue.repository}' allows branch publication."
                    if task.repository_source.allow_branch_push
                    else f"Branch publication is disabled for repository source '{task.issue.repository}'."
                ),
                "policy_blocked",
            )
        add_check(
            "git_available",
            "Git is available",
            shutil.which("git") is not None,
            "Git is available for branch publication." if shutil.which("git") is not None else "Git is required to publish a prepared branch.",
            "tool_missing",
        )

        if task.repository_source is not None:
            try:
                remote_url = self.executor._resolve_publication_remote(task.issue, task.repository_source)
                add_check(
                    "publication_target",
                    "Publication target resolves",
                    True,
                    f"Publication target '{remote_url}' is ready for branch publication.",
                )
            except (FileNotFoundError, ValueError) as exc:
                add_check(
                    "publication_target",
                    "Publication target resolves",
                    False,
                    str(exc),
                    self._classify_branch_publication_failure(str(exc)),
                )

            credential_env_var, require_credential = self.executor._resolve_publication_credentials(task.repository_source)
            credential_present = bool(credential_env_var and os.getenv(credential_env_var))
            if require_credential:
                add_check(
                    "publication_credential",
                    "Required publication credential is present",
                    bool(credential_env_var) and credential_present,
                    (
                        f"Required publication credential env var '{credential_env_var}' is present."
                        if credential_env_var and credential_present
                        else f"Missing required publication credential env var '{credential_env_var or 'unconfigured'}'."
                    ),
                    "credential_missing",
                )
            elif credential_env_var:
                add_check(
                    "publication_credential",
                    "Optional publication credential is available",
                    True,
                    (
                        f"Optional publication credential env var '{credential_env_var}' is present."
                        if credential_present
                        else f"Optional publication credential env var '{credential_env_var}' is not present."
                    ),
                )

        if prepared_repository_path is not None and prepared_repository_path.exists() and prepared_commit_sha and shutil.which("git") is not None:
            current_commit = self.executor._capture_git_output(prepared_repository_path, ["rev-parse", "HEAD"])
            add_check(
                "prepared_head",
                "Prepared branch head matches commit",
                bool(current_commit) and current_commit == prepared_commit_sha,
                (
                    f"Prepared branch HEAD matches commit {prepared_commit_sha[:12]}."
                    if current_commit and current_commit == prepared_commit_sha
                    else "Prepared commit no longer matches the branch HEAD; rerun execution before publication."
                ),
                "task_not_ready",
            )

        blockers = [check for check in checks if check["status"] == "fail"]
        preflight_status = "ready"
        if blockers:
            preflight_status = "not_ready" if all(check["category"] == "task_not_ready" for check in blockers) else "blocked"
        next_action_key, next_action = self._derive_publication_next_action(
            publication_status,
            publication_attempts,
            blocking_category=blocking_category,
        )
        if blockers:
            summary = f"Branch publication {preflight_status}: {blocking_detail}"
        else:
            target = remote_url or "configured remote"
            branch = prepared_branch_name or "prepared branch"
            summary = f"Ready to publish branch '{branch}' to '{target}'."
        return {
            "kind": "branch_publication",
            "status": preflight_status,
            "can_publish": preflight_status == "ready",
            "summary": summary,
            "target": remote_url,
            "branch_name": prepared_branch_name,
            "prepared_commit_sha": prepared_commit_sha,
            "credential_env_var": credential_env_var,
            "credential_required": require_credential,
            "credential_present": credential_present,
            "failure_category": blocking_category,
            "next_action_key": next_action_key,
            "next_action": next_action,
            "blocking_checks": blockers,
            "blocking_count": len(blockers),
            "checks": checks,
        }

    def _build_pr_publication_preflight(
        self,
        task: PatchTask,
        audit_events: list[dict],
        pr_publication_attempts: dict | None = None,
    ) -> dict:
        pr_publication_status = self._pr_publication_status(task, audit_events)
        pr_publication_attempts = pr_publication_attempts or self._build_pr_publication_attempt_summary(audit_events)
        if task.pull_request_result is not None:
            next_action_key, next_action = self._derive_pr_publication_next_action(pr_publication_status, pr_publication_attempts)
            return {
                "kind": "pull_request_publication",
                "status": "published",
                "can_publish": False,
                "summary": (
                    f"Pull request '{task.pull_request_result.external_id}' is already published at "
                    f"{task.pull_request_result.url}."
                ),
                "publication_mode": task.pull_request_result.publication_mode,
                "base_branch": task.pull_request_result.base_branch,
                "head_branch": task.pull_request_result.head_branch,
                "failure_category": None,
                "next_action_key": next_action_key,
                "next_action": next_action,
                "blocking_checks": [],
                "blocking_count": 0,
                "checks": [],
            }

        checks: list[dict] = []
        blocking_category: str | None = None
        blocking_detail: str | None = None
        credential_env_var: str | None = None
        require_credential = False
        credential_present = False
        publication_mode: str | None = None
        base_branch: str | None = None
        head_branch = task.publication_result.remote_branch if task.publication_result is not None else None

        def add_check(key: str, label: str, passed: bool, detail: str, category: str | None = None) -> None:
            nonlocal blocking_category, blocking_detail
            status = "pass" if passed else "fail"
            entry = {
                "key": key,
                "label": label,
                "status": status,
                "detail": detail,
                "category": None if passed else (category or "unknown"),
            }
            checks.append(entry)
            if not passed and blocking_category is None:
                blocking_category = entry["category"]
                blocking_detail = detail

        add_check(
            "task_state",
            "Task is PR-ready",
            task.state == TaskState.PR_READY,
            "Task is PR-ready for PR publication." if task.state == TaskState.PR_READY else "Task must be PR-ready before PR publication.",
            "task_not_ready",
        )
        add_check(
            "published_branch",
            "Published branch exists",
            task.publication_result is not None,
            (
                f"Published branch '{task.publication_result.remote_branch}' is available for PR publication."
                if task.publication_result is not None
                else "PR publication requires a published branch."
            ),
            "task_not_ready",
        )
        add_check(
            "pr_draft",
            "Prepared PR draft exists",
            task.pr_draft is not None,
            "Prepared PR draft is available for publication." if task.pr_draft is not None else "PR publication requires a prepared PR draft.",
            "task_not_ready",
        )
        add_check(
            "repository_source",
            "Registered repository source exists",
            task.repository_source is not None,
            (
                f"Repository source '{task.repository_source.repository}' is configured for PR publication."
                if task.repository_source is not None
                else "PR publication requires a registered repository source."
            ),
            "task_not_ready",
        )

        if task.repository_source is not None:
            add_check(
                "pr_policy",
                "PR publication is enabled",
                task.repository_source.allow_pr_publication,
                (
                    f"Repository source '{task.issue.repository}' allows PR publication."
                    if task.repository_source.allow_pr_publication
                    else f"PR publication is disabled for repository source '{task.issue.repository}'."
                ),
                "policy_blocked",
            )
            try:
                publication_mode = self.github._normalize_pr_publication_mode(task.repository_source.pr_publication_mode)
                base_branch = task.repository_source.pr_base_branch or task.repository_source.repository_ref or task.issue.repository_ref or "main"
                add_check(
                    "pr_mode",
                    "PR publication mode is configured",
                    True,
                    f"PR publication mode '{publication_mode}' will target base branch '{base_branch}'.",
                )
            except ValueError as exc:
                add_check(
                    "pr_mode",
                    "PR publication mode is configured",
                    False,
                    str(exc),
                    "policy_blocked",
                )

            credential_env_var, require_credential = self.github._resolve_pr_publication_credentials(task.repository_source)
            credential_present = bool(credential_env_var and os.getenv(credential_env_var))
            if require_credential:
                add_check(
                    "pr_credential",
                    "Required PR publication credential is present",
                    bool(credential_env_var) and credential_present,
                    (
                        f"Required PR publication credential env var '{credential_env_var}' is present."
                        if credential_env_var and credential_present
                        else f"Missing required PR publication credential env var '{credential_env_var or 'unconfigured'}'."
                    ),
                    "credential_missing",
                )
            elif credential_env_var:
                add_check(
                    "pr_credential",
                    "Optional PR publication credential is available",
                    True,
                    (
                        f"Optional PR publication credential env var '{credential_env_var}' is present."
                        if credential_present
                        else f"Optional PR publication credential env var '{credential_env_var}' is not present."
                    ),
                )

            if publication_mode == "github_cli":
                add_check(
                    "github_provider",
                    "Provider supports GitHub CLI publication",
                    task.repository_source.provider.lower().startswith("github"),
                    (
                        f"Provider '{task.repository_source.provider}' is compatible with GitHub CLI publication."
                        if task.repository_source.provider.lower().startswith("github")
                        else "github_cli PR publication requires a GitHub repository source provider."
                    ),
                    "provider_error",
                )
                add_check(
                    "github_cli",
                    "GitHub CLI is available",
                    shutil.which("gh") is not None,
                    "GitHub CLI is available for PR publication." if shutil.which("gh") is not None else "GitHub CLI is required for github_cli PR publication.",
                    "tool_missing",
                )

        blockers = [check for check in checks if check["status"] == "fail"]
        preflight_status = "ready"
        if blockers:
            preflight_status = "not_ready" if all(check["category"] == "task_not_ready" for check in blockers) else "blocked"
        next_action_key, next_action = self._derive_pr_publication_next_action(
            pr_publication_status,
            pr_publication_attempts,
            blocking_category=blocking_category,
        )
        if blockers:
            summary = f"PR publication {preflight_status}: {blocking_detail}"
        else:
            summary = (
                f"Ready to publish a pull request from '{head_branch or 'published branch'}' "
                f"into '{base_branch or 'main'}' using mode '{publication_mode or 'record_only'}'."
            )
        return {
            "kind": "pull_request_publication",
            "status": preflight_status,
            "can_publish": preflight_status == "ready",
            "summary": summary,
            "publication_mode": publication_mode,
            "base_branch": base_branch,
            "head_branch": head_branch,
            "credential_env_var": credential_env_var,
            "credential_required": require_credential,
            "credential_present": credential_present,
            "failure_category": blocking_category,
            "next_action_key": next_action_key,
            "next_action": next_action,
            "blocking_checks": blockers,
            "blocking_count": len(blockers),
            "checks": checks,
        }


    def _build_publication_doctor(
        self,
        task: PatchTask,
        audit_events: list[dict],
        publication_attempts: dict | None = None,
        preflight: dict | None = None,
    ) -> dict:
        publication_attempts = publication_attempts or self._build_publication_attempt_summary(audit_events)
        preflight = preflight or self._build_publication_preflight(
            task,
            audit_events,
            publication_attempts=publication_attempts,
        )
        publication_status = self._publication_status(task, audit_events)
        live_probes = self._build_publication_live_probes(task, preflight)
        live_probe_failure_count = sum(1 for probe in live_probes if probe["status"] == "fail")
        doctor_action_key, doctor_action = self._derive_publication_doctor_action(preflight, live_probes)
        run_state_key, run_state = self._derive_publication_run_state(task, publication_status, preflight, live_probes)
        recommended_commands = self._build_publication_doctor_commands(
            task,
            preflight,
            publication_status,
            live_probes,
        )
        remediation_steps = self._build_publication_doctor_steps(task, preflight, publication_status)
        if preflight["status"] == "published":
            summary = "Branch publication is already complete. Move on to PR publication or final review."
        elif preflight["status"] == "ready" and live_probe_failure_count > 0:
            summary = (
                "Branch publication preflight is ready, but live diagnostics found "
                f"{live_probe_failure_count} issue(s) to review before publish."
            )
        elif preflight["status"] == "ready" and publication_status == "failed":
            summary = "Branch publication is ready to retry. The current blockers are cleared, so you can retry publish now."
        elif preflight["status"] == "ready":
            summary = "Branch publication is ready. Review the target once more, then publish the prepared branch."
        elif preflight["status"] == "blocked":
            summary = f"Branch publication is blocked by {preflight['blocking_count']} check(s). Follow the remediation steps before retrying publish."
        else:
            summary = "Branch publication prerequisites are not ready yet. Prepare the task and branch state before publishing."
        return {
            "kind": "branch_publication_doctor",
            "status": preflight["status"],
            "summary": summary,
            "next_action_key": doctor_action_key,
            "next_action": doctor_action,
            "doctor_action_key": doctor_action_key,
            "doctor_action": doctor_action,
            "run_state_key": run_state_key,
            "run_state": run_state,
            "preflight_next_action_key": preflight["next_action_key"],
            "preflight_next_action": preflight["next_action"],
            "retry_ready": publication_status == "failed",
            "recommended_commands": recommended_commands,
            "remediation_steps": remediation_steps,
            "blocking_categories": [check["category"] for check in preflight["blocking_checks"] if check["category"]],
            "blocking_checks": preflight["blocking_checks"],
            "checks": preflight["checks"],
            "live_probes": live_probes,
            "live_probe_failure_count": live_probe_failure_count,
            "latest_failure": publication_attempts["latest_failure"],
        }

    def _build_pr_publication_doctor(
        self,
        task: PatchTask,
        audit_events: list[dict],
        pr_publication_attempts: dict | None = None,
        preflight: dict | None = None,
    ) -> dict:
        pr_publication_attempts = pr_publication_attempts or self._build_pr_publication_attempt_summary(audit_events)
        preflight = preflight or self._build_pr_publication_preflight(
            task,
            audit_events,
            pr_publication_attempts=pr_publication_attempts,
        )
        pr_publication_status = self._pr_publication_status(task, audit_events)
        live_probes = self._build_pr_publication_live_probes(task, preflight)
        live_probe_failure_count = sum(1 for probe in live_probes if probe["status"] == "fail")
        doctor_action_key, doctor_action = self._derive_pr_publication_doctor_action(preflight, live_probes)
        run_state_key, run_state = self._derive_pr_publication_run_state(task, pr_publication_status, preflight, live_probes)
        recommended_commands = self._build_pr_publication_doctor_commands(
            task,
            preflight,
            pr_publication_status,
            live_probes,
        )
        remediation_steps = self._build_pr_publication_doctor_steps(task, preflight, pr_publication_status)
        if preflight["status"] == "published":
            summary = "PR publication is already complete. Review the published PR and complete the task when ready."
        elif preflight["status"] == "ready" and live_probe_failure_count > 0:
            summary = (
                "PR publication preflight is ready, but live diagnostics found "
                f"{live_probe_failure_count} issue(s) to review before publish."
            )
        elif preflight["status"] == "ready" and pr_publication_status == "failed":
            summary = "PR publication is ready to retry. The current blockers are cleared, so you can retry PR publication now."
        elif preflight["status"] == "ready":
            summary = "PR publication is ready. Review the draft once more, then publish the pull request."
        elif preflight["status"] == "blocked":
            summary = f"PR publication is blocked by {preflight['blocking_count']} check(s). Follow the remediation steps before retrying PR publication."
        else:
            summary = "PR publication prerequisites are not ready yet. Prepare the branch and draft state before publishing the pull request."
        return {
            "kind": "pull_request_publication_doctor",
            "status": preflight["status"],
            "summary": summary,
            "next_action_key": doctor_action_key,
            "next_action": doctor_action,
            "doctor_action_key": doctor_action_key,
            "doctor_action": doctor_action,
            "run_state_key": run_state_key,
            "run_state": run_state,
            "preflight_next_action_key": preflight["next_action_key"],
            "preflight_next_action": preflight["next_action"],
            "retry_ready": pr_publication_status == "failed",
            "recommended_commands": recommended_commands,
            "remediation_steps": remediation_steps,
            "blocking_categories": [check["category"] for check in preflight["blocking_checks"] if check["category"]],
            "blocking_checks": preflight["blocking_checks"],
            "checks": preflight["checks"],
            "live_probes": live_probes,
            "live_probe_failure_count": live_probe_failure_count,
            "latest_failure": pr_publication_attempts["latest_failure"],
        }

    def _build_publication_doctor_commands(
        self,
        task: PatchTask,
        preflight: dict,
        publication_status: str,
        live_probes: list[dict],
    ) -> list[str]:
        commands = [f"python -m fixflow publish-check {task.id}"]
        category = preflight["failure_category"]
        target = preflight.get("target")
        failed_probe_keys = {probe["key"] for probe in live_probes if probe["status"] == "fail"}
        if "git_binary" in failed_probe_keys:
            commands.append("git --version")
        if "local_publication_target" in failed_probe_keys:
            commands.append(f"python -m fixflow repo-show {task.issue.repository}")
        if "remote_publication_target" in failed_probe_keys and target:
            commands.append(f"git ls-remote --heads {target} HEAD")
            commands.append(f"python -m fixflow repo-show {task.issue.repository}")
        if "prepared_worktree_clean" in failed_probe_keys:
            commands.append("git status --short")
            commands.append(f"python -m fixflow review-show {task.id}")
        if preflight["status"] == "published":
            if task.pull_request_result is None and task.publication_result is not None:
                commands.append(f"python -m fixflow publish-pr-check {task.id}")
            return self._dedupe_advice_items(commands)
        if preflight["status"] == "ready":
            if publication_status == "failed":
                commands.append(f'python -m fixflow retry-publish {task.id} --note "publish blocker fixed"')
            else:
                commands.append(f"python -m fixflow publish {task.id}")
            return self._dedupe_advice_items(commands)
        if category == "task_not_ready":
            if task.state == TaskState.WAITING_FOR_APPROVAL:
                commands.append(f"python -m fixflow approve {task.id}")
            elif task.state == TaskState.REJECTED:
                commands.append(f'python -m fixflow resubmit {task.id} --note "ready for another approval pass"')
            elif task.state == TaskState.APPROVED:
                commands.append(f"python -m fixflow execute {task.id}")
            else:
                commands.append(f"python -m fixflow review-show {task.id}")
        elif category in {"target_missing", "target_invalid", "policy_blocked"}:
            commands.append(f"python -m fixflow repo-show {task.issue.repository}")
        elif category == "tool_missing":
            commands.append("git --version")
        else:
            commands.append(f"python -m fixflow review-show {task.id}")
        return self._dedupe_advice_items(commands)

    def _build_pr_publication_doctor_commands(
        self,
        task: PatchTask,
        preflight: dict,
        pr_publication_status: str,
        live_probes: list[dict],
    ) -> list[str]:
        commands = [f"python -m fixflow publish-pr-check {task.id}"]
        category = preflight["failure_category"]
        failed_probe_keys = {probe["key"] for probe in live_probes if probe["status"] == "fail"}
        if "gh_binary" in failed_probe_keys or "gh_auth_status" in failed_probe_keys:
            commands.append("gh auth status")
        if "gh_repo_access" in failed_probe_keys:
            commands.append(f"gh repo view {task.issue.repository} --json nameWithOwner")
            commands.append(f"python -m fixflow repo-show {task.issue.repository}")
        if preflight["status"] == "published":
            commands.append(f"python -m fixflow review-show {task.id}")
            return self._dedupe_advice_items(commands)
        if preflight["status"] == "ready":
            if pr_publication_status == "failed":
                commands.append(f'python -m fixflow retry-publish-pr {task.id} --note "pr blocker fixed"')
            else:
                commands.append(f"python -m fixflow publish-pr {task.id}")
            return self._dedupe_advice_items(commands)
        if category == "task_not_ready":
            if task.publication_result is None and task.execution_result is not None and task.execution_result.prepared_commit is not None:
                commands.append(f"python -m fixflow publish {task.id}")
            elif task.state == TaskState.WAITING_FOR_APPROVAL:
                commands.append(f"python -m fixflow approve {task.id}")
            elif task.state == TaskState.REJECTED:
                commands.append(f'python -m fixflow resubmit {task.id} --note "ready for another approval pass"')
            elif task.state == TaskState.APPROVED:
                commands.append(f"python -m fixflow execute {task.id}")
            else:
                commands.append(f"python -m fixflow review-show {task.id}")
        elif category in {"policy_blocked", "provider_error", "provider_response"}:
            commands.append(f"python -m fixflow repo-show {task.issue.repository}")
            commands.append("gh auth status")
        elif category == "tool_missing":
            commands.append("gh --version")
        else:
            commands.append(f"python -m fixflow review-show {task.id}")
        return self._dedupe_advice_items(commands)

    def _build_publication_doctor_steps(
        self,
        task: PatchTask,
        preflight: dict,
        publication_status: str,
    ) -> list[str]:
        steps: list[str] = []
        category = preflight["failure_category"]
        credential_env = preflight.get("credential_env_var") or "the configured publication credential env var"
        if preflight["status"] == "published":
            steps.append("Branch publication is already complete; continue with PR publication or final completion review.")
            return self._dedupe_advice_items(steps)
        if preflight["status"] == "ready":
            if publication_status == "failed":
                steps.append("Review the latest branch publication failure detail, confirm the blocker is fixed, and retry publish with an audit note.")
            else:
                steps.append("Review the branch target and publish the prepared branch.")
            return self._dedupe_advice_items(steps)
        if category == "credential_missing":
            steps.append(f"Populate the required branch publication credential env var '{credential_env}'.")
            steps.append("Re-run the branch publication preflight after the credential is available.")
        elif category in {"target_missing", "target_invalid"}:
            steps.append("Inspect the repository source branch publication target and correct the configured remote.")
            steps.append("Re-run the branch publication preflight after updating the repository source.")
        elif category == "tool_missing":
            steps.append("Install git and ensure it is available on PATH for the publish step.")
        elif category == "policy_blocked":
            steps.append("Update the repository source policy to allow branch publication before retrying publish.")
        elif category == "task_not_ready":
            if task.state == TaskState.WAITING_FOR_APPROVAL:
                steps.append("Approve the task before attempting branch publication.")
            elif task.state == TaskState.REJECTED:
                steps.append("Resubmit or revise the rejected task before branch publication.")
            elif task.state == TaskState.APPROVED:
                steps.append("Execute the approved task to prepare the branch and commit before publication.")
            else:
                steps.append("Bring the task back to a PR-ready state with a prepared commit before branch publication.")
        elif category == "provider_error":
            steps.append("Inspect the remote push error detail and repository permissions before retrying branch publication.")
        else:
            steps.append("Inspect the latest branch publication failure detail before retrying.")
        return self._dedupe_advice_items(steps)

    def _build_pr_publication_doctor_steps(
        self,
        task: PatchTask,
        preflight: dict,
        pr_publication_status: str,
    ) -> list[str]:
        steps: list[str] = []
        category = preflight["failure_category"]
        credential_env = preflight.get("credential_env_var") or "the configured PR publication credential env var"
        if preflight["status"] == "published":
            steps.append("PR publication is already complete; review the published PR and complete the task when ready.")
            return self._dedupe_advice_items(steps)
        if preflight["status"] == "ready":
            if pr_publication_status == "failed":
                steps.append("Review the latest PR publication failure detail, confirm the blocker is fixed, and retry PR publication with an audit note.")
            else:
                steps.append("Review the draft title, body, and base/head branches, then publish the pull request.")
            return self._dedupe_advice_items(steps)
        if category == "credential_missing":
            steps.append(f"Populate the required PR publication credential env var '{credential_env}'.")
            steps.append("Re-run the PR publication preflight after the credential is available.")
        elif category == "tool_missing":
            steps.append("Install GitHub CLI and ensure it is available on PATH for PR publication.")
        elif category in {"provider_error", "provider_response"}:
            steps.append("Inspect GitHub CLI output, repository permissions, and provider settings before retrying PR publication.")
        elif category == "policy_blocked":
            steps.append("Update the repository source policy or PR publication mode before retrying PR publication.")
        elif category == "task_not_ready":
            if task.publication_result is None:
                steps.append("Publish the prepared branch before attempting PR publication.")
            elif task.state == TaskState.WAITING_FOR_APPROVAL:
                steps.append("Approve and execute the task before attempting PR publication.")
            else:
                steps.append("Bring the task back to a PR-ready state with a published branch and PR draft before publishing the PR.")
        else:
            steps.append("Inspect the latest PR publication failure detail before retrying.")
        return self._dedupe_advice_items(steps)

    def _build_publication_live_probes(self, task: PatchTask, preflight: dict) -> list[dict]:
        probes: list[dict] = []
        git_binary = shutil.which("git")
        probes.append(
            {
                "key": "git_binary",
                "label": "Git binary on PATH",
                "status": "pass" if git_binary else "fail",
                "detail": f"Using git binary '{git_binary}'." if git_binary else "Git is not available on PATH.",
                "command": "git --version",
            }
        )

        prepared_repository_path = (
            Path(task.execution_result.prepared_repository_path)
            if task.execution_result is not None and task.execution_result.prepared_repository_path
            else None
        )
        if prepared_repository_path is not None and prepared_repository_path.exists() and git_binary:
            probe = self._run_diagnostic_command(
                ["git", "status", "--short"],
                cwd=prepared_repository_path,
            )
            output = probe["output"]
            if probe["returncode"] == 0 and not output:
                status = "pass"
                detail = "Prepared repository worktree is clean."
            elif probe["returncode"] == 0:
                status = "fail"
                detail = f"Prepared repository worktree has pending changes: {output}"
            else:
                status = "fail"
                detail = f"Unable to inspect prepared repository worktree: {output or 'unknown error'}"
            probes.append(
                {
                    "key": "prepared_worktree_clean",
                    "label": "Prepared repository worktree is clean",
                    "status": status,
                    "detail": detail,
                    "command": "git status --short",
                }
            )

        target = preflight.get("target")
        if target:
            local_target = self.executor._resolve_local_filesystem_path(target)
            if local_target is not None:
                is_git_repo = self.executor._is_git_repository_path(local_target)
                probes.append(
                    {
                        "key": "local_publication_target",
                        "label": "Local publication target is a git repository",
                        "status": "pass" if is_git_repo else "fail",
                        "detail": (
                            f"Local publication target '{local_target}' is a git repository."
                            if is_git_repo
                            else f"Local publication target '{local_target}' is not a git repository."
                        ),
                        "command": f"python -m fixflow repo-show {task.issue.repository}",
                    }
                )
            elif git_binary:
                probe = self._run_diagnostic_command(
                    ["git", "ls-remote", "--heads", target, "HEAD"],
                    timeout_seconds=15,
                )
                if probe["returncode"] == 0:
                    status = "pass"
                    detail = (
                        f"Remote publication target '{target}' responded to git ls-remote."
                        if not probe["output"]
                        else f"Remote publication target '{target}' responded: {probe['output']}"
                    )
                else:
                    status = "fail"
                    detail = f"Remote publication target check failed for '{target}': {probe['output'] or 'unknown error'}"
                probes.append(
                    {
                        "key": "remote_publication_target",
                        "label": "Remote publication target is reachable",
                        "status": status,
                        "detail": detail,
                        "command": f"git ls-remote --heads {target} HEAD",
                    }
                )
            else:
                probes.append(
                    {
                        "key": "remote_publication_target",
                        "label": "Remote publication target is reachable",
                        "status": "info",
                        "detail": f"Remote publication target '{target}' could not be probed because git is unavailable.",
                        "command": f"python -m fixflow publish-check {task.id}",
                    }
                )
        return probes

    def _build_pr_publication_live_probes(self, task: PatchTask, preflight: dict) -> list[dict]:
        probes: list[dict] = []
        publication_mode = preflight.get("publication_mode")
        if publication_mode != "github_cli":
            probes.append(
                {
                    "key": "pr_publication_mode",
                    "label": "PR publication mode is local-only",
                    "status": "info",
                    "detail": f"PR publication mode '{publication_mode or 'record_only'}' does not require live GitHub CLI diagnostics.",
                    "command": f"python -m fixflow publish-pr-check {task.id}",
                }
            )
            return probes

        gh_binary = shutil.which("gh")
        probes.append(
            {
                "key": "gh_binary",
                "label": "GitHub CLI on PATH",
                "status": "pass" if gh_binary else "fail",
                "detail": f"Using GitHub CLI binary '{gh_binary}'." if gh_binary else "GitHub CLI is not available on PATH.",
                "command": "gh --version",
            }
        )
        if not gh_binary:
            return probes

        credential_env_var = preflight.get("credential_env_var")
        auth_probe = self._run_diagnostic_command(
            ["gh", "auth", "status"],
            env=self.github._build_github_cli_environment(credential_env_var),
        )
        probes.append(
            {
                "key": "gh_auth_status",
                "label": "GitHub CLI authentication status",
                "status": "pass" if auth_probe["returncode"] == 0 else "fail",
                "detail": (
                    auth_probe["output"]
                    if auth_probe["output"]
                    else "GitHub CLI authentication looks ready."
                    if auth_probe["returncode"] == 0
                    else "GitHub CLI authentication is not ready."
                ),
                "command": "gh auth status",
            }
        )
        if auth_probe["returncode"] != 0:
            return probes

        repo_probe = self._run_diagnostic_command(
            ["gh", "repo", "view", task.issue.repository, "--json", "nameWithOwner"],
            env=self.github._build_github_cli_environment(credential_env_var),
        )
        probes.append(
            {
                "key": "gh_repo_access",
                "label": "GitHub CLI can access the target repository",
                "status": "pass" if repo_probe["returncode"] == 0 else "fail",
                "detail": (
                    repo_probe["output"]
                    if repo_probe["output"]
                    else f"GitHub CLI can access repository '{task.issue.repository}'."
                    if repo_probe["returncode"] == 0
                    else f"GitHub CLI could not access repository '{task.issue.repository}'."
                ),
                "command": f"gh repo view {task.issue.repository} --json nameWithOwner",
            }
        )
        return probes

    def _run_diagnostic_command(
        self,
        command: list[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        timeout_seconds: int = 10,
    ) -> dict:
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=env,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except FileNotFoundError as exc:
            return {"returncode": None, "output": str(exc)}
        except subprocess.TimeoutExpired as exc:
            output = self._summarize_diagnostic_output((exc.stdout or "") + "\n" + (exc.stderr or ""))
            detail = output or f"Timed out after {timeout_seconds} seconds."
            return {"returncode": None, "output": detail}

        output = "\n".join(part for part in [completed.stdout.strip(), completed.stderr.strip()] if part)
        return {
            "returncode": completed.returncode,
            "output": self._summarize_diagnostic_output(output),
        }

    def _summarize_diagnostic_output(self, output: str, max_length: int = 240) -> str:
        normalized = " ".join(output.replace("\r", "\n").split())
        if len(normalized) <= max_length:
            return normalized
        return normalized[: max_length - 3] + "..."

    def _dedupe_advice_items(self, items: list[str]) -> list[str]:
        deduped: list[str] = []
        for item in items:
            candidate = str(item).strip()
            if candidate and candidate not in deduped:
                deduped.append(candidate)
        return deduped

    def _derive_publication_doctor_action(self, preflight: dict, live_probes: list[dict]) -> tuple[str, str]:
        failed_probe_keys = {probe["key"] for probe in live_probes if probe["status"] == "fail"}
        if "git_binary" in failed_probe_keys:
            return "install_git", "Install git or add it to PATH before branch publication."
        if "prepared_worktree_clean" in failed_probe_keys:
            return "inspect_prepared_worktree", "Inspect the prepared repository worktree before branch publication."
        if "local_publication_target" in failed_probe_keys:
            return "fix_publication_target", "Fix the repository branch publication target before publishing the prepared branch."
        if "remote_publication_target" in failed_probe_keys:
            return "verify_remote_publication_target", "Verify the remote publication target and network reachability before publishing the prepared branch."
        return preflight["next_action_key"], preflight["next_action"]

    def _derive_pr_publication_doctor_action(self, preflight: dict, live_probes: list[dict]) -> tuple[str, str]:
        failed_probe_keys = {probe["key"] for probe in live_probes if probe["status"] == "fail"}
        if "gh_binary" in failed_probe_keys:
            return "install_github_cli", "Install GitHub CLI before publishing the pull request."
        if "gh_auth_status" in failed_probe_keys:
            return "authenticate_github_cli", "Authenticate GitHub CLI before publishing the pull request."
        if "gh_repo_access" in failed_probe_keys:
            return "verify_github_repo_access", "Verify GitHub CLI repository access and token scope before publishing the pull request."
        return preflight["next_action_key"], preflight["next_action"]

    def _derive_publication_run_state(
        self,
        task: PatchTask,
        publication_status: str,
        preflight: dict,
        live_probes: list[dict],
    ) -> tuple[str, str]:
        if task.publication_result is not None or publication_status == "published":
            return "completed", "Branch publication is already complete."
        if task.state != TaskState.PR_READY and publication_status == "none":
            return "none", "Branch publication is not active until the task reaches PR-ready."
        if preflight["status"] == "ready":
            if any(probe["status"] == "fail" for probe in live_probes):
                return "fix_then_run", "Resolve the live publication doctor findings before publishing or retrying the branch."
            return "ready_now", "Branch publication can run now."
        if preflight["status"] == "blocked":
            return "fix_then_run", "Resolve branch publication blockers before publishing or retrying the branch."
        if preflight["status"] == "not_ready":
            return "wait_for_prerequisites", "Finish task and branch prerequisites before branch publication."
        return "none", "No branch publication action is active right now."

    def _derive_pr_publication_run_state(
        self,
        task: PatchTask,
        pr_publication_status: str,
        preflight: dict,
        live_probes: list[dict],
    ) -> tuple[str, str]:
        if task.pull_request_result is not None or pr_publication_status == "published":
            return "completed", "PR publication is already complete."
        if task.state != TaskState.PR_READY and pr_publication_status == "none":
            return "none", "PR publication is not active until the task reaches PR-ready."
        if preflight["status"] == "ready":
            if any(probe["status"] == "fail" for probe in live_probes):
                return "fix_then_run", "Resolve the live PR publication doctor findings before publishing or retrying the pull request."
            return "ready_now", "PR publication can run now."
        if preflight["status"] == "blocked":
            return "fix_then_run", "Resolve PR publication blockers before publishing or retrying the pull request."
        if preflight["status"] == "not_ready":
            return "wait_for_prerequisites", "Finish branch and review prerequisites before PR publication."
        return "none", "No PR publication action is active right now."

    def _derive_publication_next_action(
        self,
        publication_status: str,
        publication_attempts: dict,
        *,
        blocking_category: str | None = None,
    ) -> tuple[str, str]:
        category = blocking_category
        if category is None and publication_status == "published":
            return "none", "No branch publication action suggested right now."
        if category is None and publication_status == "none":
            return "none", "No branch publication action suggested right now."
        if category is None and publication_status in {"pending", "failed"}:
            if publication_attempts["latest_failure_category"] is None:
                return "publish_branch", "Publish the prepared branch to the configured remote."
            return "publish_branch", "Publish the prepared branch to the configured remote."
        if category is None:
            return "none", "No branch publication action suggested right now."
        if category == "credential_missing":
            return "configure_publication_credential", "Populate the configured branch publication credential and retry publish."
        if category in {"target_missing", "target_invalid"}:
            return "fix_publication_target", "Fix the repository branch publication target before retrying publish."
        if category == "tool_missing":
            return "install_git", "Install git or add it to PATH before retrying branch publication."
        if category == "provider_error":
            return "inspect_publication_provider_error", "Inspect the remote push error and repository permissions before retrying branch publication."
        if category == "policy_blocked":
            return "review_publication_policy", "Review the repository branch publication policy before retrying publish."
        if category == "task_not_ready":
            return "prepare_branch_publication_prerequisites", "Prepare the branch publication prerequisites before retrying."
        return "investigate_publication_failure", "Inspect the latest branch publication failure detail before retrying."

    def _derive_pr_publication_next_action(
        self,
        pr_publication_status: str,
        pr_publication_attempts: dict,
        *,
        blocking_category: str | None = None,
    ) -> tuple[str, str]:
        category = blocking_category
        if category is None and pr_publication_status == "published":
            return "none", "No PR publication action suggested right now."
        if category is None and pr_publication_status == "none":
            return "none", "No PR publication action suggested right now."
        if category is None and pr_publication_status in {"pending", "failed"}:
            if pr_publication_attempts["latest_failure_category"] is None:
                return "publish_pull_request", "Publish the prepared pull request from the published branch."
            return "publish_pull_request", "Publish the prepared pull request from the published branch."
        if category is None:
            return "none", "No PR publication action suggested right now."
        if category == "credential_missing":
            return "configure_pr_publication_credential", "Populate the configured PR publication credential and retry PR publication."
        if category == "tool_missing":
            return "install_github_cli", "Install or authenticate GitHub CLI before retrying PR publication."
        if category in {"provider_error", "provider_response"}:
            return "inspect_pr_provider_error", "Inspect GitHub CLI output and repository permissions before retrying PR publication."
        if category == "policy_blocked":
            return "review_pr_publication_policy", "Review the repository PR publication policy before retrying PR publication."
        if category == "task_not_ready":
            return "prepare_pr_publication_prerequisites", "Prepare the PR publication prerequisites before retrying."
        return "investigate_pr_publication_failure", "Inspect the latest PR publication failure detail before retrying."

    def _format_retry_request_detail(
        self,
        prefix: str,
        latest_failure: dict | None,
        note: str | None,
    ) -> str:
        detail = prefix + "."
        if latest_failure is not None:
            detail += f" Latest failure: {latest_failure['detail']}"
        if note:
            detail += f" Note: {note.strip()}"
        return detail

    def _classify_branch_publication_failure(self, detail: str) -> str:
        candidate = detail.lower()
        if "missing required publication credential env var" in candidate or "missing branch publication credential" in candidate:
            return "credential_missing"
        if "branch publication is disabled" in candidate:
            return "policy_blocked"
        if "publication target path does not exist" in candidate:
            return "target_missing"
        if "publication target is not a git repository" in candidate or "does not define a publication target" in candidate:
            return "target_invalid"
        if "git is required" in candidate:
            return "tool_missing"
        if "branch publication failed to" in candidate:
            return "provider_error"
        if "prepared branch name is required" in candidate or "does not have a prepared" in candidate:
            return "task_not_ready"
        return "unknown"

    def _classify_pr_publication_failure(self, detail: str) -> str:
        candidate = detail.lower()
        if "missing required pr publication credential env var" in candidate or "missing pr publication credential" in candidate:
            return "credential_missing"
        if "pr publication is disabled" in candidate:
            return "policy_blocked"
        if "github cli is required" in candidate:
            return "tool_missing"
        if "did not return a pull request url" in candidate:
            return "provider_response"
        if "github cli pr publication failed" in candidate or "github cli returned" in candidate:
            return "provider_error"
        if "requires a published branch" in candidate or "does not have a prepared pr draft" in candidate or "requires a registered repository source" in candidate:
            return "task_not_ready"
        return "unknown"

    def _build_delivery_conflict_detail(
        self,
        record: GitHubDeliveryRecord,
        issue: IssueRef,
        webhook: GitHubWebhookContext,
    ) -> str | None:
        conflicts: list[str] = []
        if record.event_name != webhook.event_name:
            conflicts.append(f"event '{record.event_name}' != '{webhook.event_name}'")
        if record.action != webhook.action:
            conflicts.append(f"action '{record.action}' != '{webhook.action}'")
        if record.repository != issue.repository:
            conflicts.append(f"repository '{record.repository}' != '{issue.repository}'")
        if record.issue_external_id != issue.external_id:
            conflicts.append(f"issue '{record.issue_external_id}' != '{issue.external_id}'")
        if not conflicts:
            return None
        return (
            f"GitHub delivery '{record.delivery_id}' conflicted with an existing record: "
            + "; ".join(conflicts)
            + "."
        )

    def _format_webhook_detail(self, webhook: GitHubWebhookContext) -> str:
        detail_parts = [
            f"GitHub {webhook.event_name} webhook received",
            f"action '{webhook.action}'",
        ]
        if webhook.delivery_id:
            detail_parts.append(f"delivery '{webhook.delivery_id}'")
        if webhook.sender_login:
            detail_parts.append(f"sender '{webhook.sender_login}'")
        detail_parts.append(
            "signature verified" if webhook.signature_verified else "signature not verified"
        )
        return ", ".join(detail_parts) + "."

    def _format_webhook_redelivery_detail(
        self,
        record: GitHubDeliveryRecord,
        webhook: GitHubWebhookContext,
    ) -> str:
        detail = (
            f"GitHub delivery '{record.delivery_id}' redelivered for {record.repository} / {record.issue_external_id}; "
            f"attempt {record.attempt_count}."
        )
        if webhook.sender_login:
            detail += f" Sender '{webhook.sender_login}'."
        return detail

    def _format_delivery_record_detail(self, record: GitHubDeliveryRecord) -> str:
        detail = (
            f"Recorded GitHub delivery '{record.delivery_id}' for {record.repository} / {record.issue_external_id} "
            f"as task '{record.task_id}'."
        )
        if record.signature_verified:
            detail += " Signature verified."
        return detail

    def _format_approval_detail(self, comment: str | None) -> str:
        detail = "Task approved for execution."
        if comment and comment.strip():
            detail += f" Comment: {comment.strip()}"
        return detail

    def _format_rejection_detail(self, reason: str) -> str:
        return f"Task rejected before execution. Reason: {reason.strip()}"

    def _format_resubmission_detail(self, comment: str | None) -> str:
        detail = "Task resubmitted for review."
        if comment and comment.strip():
            detail += f" Comment: {comment.strip()}"
        return detail

    def _format_delivery_conflict_acknowledged_detail(self, record: GitHubDeliveryRecord) -> str:
        detail = (
            f"Acknowledged delivery conflict for '{record.delivery_id}' after {record.conflict_count} conflict(s)"
        )
        if record.conflict_acknowledged_by:
            detail += f" by '{record.conflict_acknowledged_by}'"
        if record.conflict_acknowledgement_note:
            detail += f". Note: {record.conflict_acknowledgement_note}"
        else:
            detail += "."
        return detail

    def _format_repository_source_detail(self, issue: IssueRef, source: RepositorySource) -> str:
        detail = f"Resolved repository source for {issue.repository} via provider '{source.provider}'"
        if issue.repository_ref:
            detail += f" at ref '{issue.repository_ref}'"
        detail += f" using clone strategy '{source.clone_strategy}'"
        if source.clone_url_template:
            detail += f" with clone URL template '{source.clone_url_template}'"
        if source.allow_network_clone:
            detail += " with network clone enabled"
        else:
            detail += " with network clone disabled"
        if source.credential_env_var:
            detail += f" and credential env '{source.credential_env_var}'"
            if source.require_credential:
                detail += " required"
        if source.allow_branch_push:
            detail += " with branch publication enabled"
        else:
            detail += " with branch publication disabled"
        publish_credential_env = source.publish_credential_env_var or source.credential_env_var
        if publish_credential_env:
            detail += f" and publish credential env '{publish_credential_env}'"
            if source.require_publish_credential:
                detail += " required"
        if source.allow_pr_publication:
            detail += f" with PR publication enabled in mode '{source.pr_publication_mode}'"
        else:
            detail += " with PR publication disabled"
        pr_credential_env = source.pr_credential_env_var or source.publish_credential_env_var or source.credential_env_var
        if pr_credential_env:
            detail += f" and PR credential env '{pr_credential_env}'"
            if source.require_pr_credential:
                detail += " required"
        if source.pr_base_branch:
            detail += f" targeting base branch '{source.pr_base_branch}'"
        detail += "."
        return detail

    def _format_repository_prepared_detail(
        self,
        provenance: RepositoryProvenance,
        prepared_branch_name: str | None,
    ) -> str:
        detail = (
            f"Prepared repository '{provenance.repository}' via provider '{provenance.provider}' "
            f"from {provenance.source_kind} source '{provenance.source_location}' "
            f"using {provenance.preparation_mode} with clone strategy '{provenance.clone_strategy}'"
        )
        if provenance.network_clone_allowed:
            detail += " and network clone enabled"
        else:
            detail += " and network clone disabled"
        if provenance.credential_env_var:
            detail += f" using credential env '{provenance.credential_env_var}'"
            if provenance.credential_required:
                detail += " (required)"
            detail += ", present" if provenance.credential_present else ", missing"
        if provenance.requested_ref:
            detail += f" at ref '{provenance.requested_ref}'"
        if prepared_branch_name:
            detail += f" on branch '{prepared_branch_name}'"
        detail += "."
        return detail

    def _format_commit_detail(self, prepared_commit: PreparedCommit, prepared_branch_name: str | None) -> str:
        detail = f"Prepared commit {prepared_commit.commit_sha[:12]} with message '{prepared_commit.message}'"
        if prepared_branch_name:
            detail += f" on branch '{prepared_branch_name}'"
        detail += (
            ". Working tree clean after commit."
            if not prepared_commit.post_commit_git_status
            else f". Post-commit status: {prepared_commit.post_commit_git_status}"
        )
        return detail

    def _format_publication_detail(self, publication_result: PublicationResult) -> str:
        detail = (
            f"Published branch '{publication_result.remote_branch}' to '{publication_result.remote_url}' "
            f"at commit {publication_result.published_commit_sha[:12]} via provider '{publication_result.provider}'"
        )
        if publication_result.credential_env_var:
            detail += f" using credential env '{publication_result.credential_env_var}'"
            if publication_result.credential_required:
                detail += " (required)"
            detail += ", present" if publication_result.credential_present else ", missing"
        if publication_result.push_output:
            detail += f". Push output: {publication_result.push_output}"
        else:
            detail += "."
        return detail

    def _format_pull_request_detail(self, pull_request_result: PullRequestPublicationResult) -> str:
        detail = (
            f"Published PR '{pull_request_result.external_id}' for repository '{pull_request_result.repository}' "
            f"from '{pull_request_result.head_branch}' into '{pull_request_result.base_branch}' "
            f"via provider '{pull_request_result.provider}' in mode '{pull_request_result.publication_mode}'"
        )
        if pull_request_result.credential_env_var:
            detail += f" using credential env '{pull_request_result.credential_env_var}'"
            if pull_request_result.credential_required:
                detail += " (required)"
            detail += ", present" if pull_request_result.credential_present else ", missing"
        detail += f". URL: {pull_request_result.url}"
        if pull_request_result.publication_output:
            detail += f". Publication output: {pull_request_result.publication_output}"
        return detail

    def _render_clone_url_template(self, repository: str, template: str) -> str:
        owner, name = self._split_repository_name(repository)
        return template.format(
            repository=repository,
            repository_owner=owner,
            repository_name=name,
        )

    def _split_repository_name(self, repository: str) -> tuple[str, str]:
        if "/" not in repository:
            raise ValueError(f"Repository '{repository}' must be in <owner>/<name> format.")
        owner, name = repository.split("/", 1)
        if not owner or not name:
            raise ValueError(f"Repository '{repository}' must be in <owner>/<name> format.")
        return owner, name

    def _fail_task(self, task: PatchTask, actor: str, detail: str) -> PatchTask:
        transition(task, TaskState.FAILED)
        self.audit.record(task, actor, "task.failed", detail)
        self.store.save(task)
        return task



















































