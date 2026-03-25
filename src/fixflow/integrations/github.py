from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from fixflow.domain.models import (
    GitHubWebhookContext,
    IssueRef,
    PatchTask,
    PR_PUBLICATION_MODES,
    PullRequestDraft,
    PullRequestPublicationResult,
    RepositorySource,
)


SUPPORTED_WEBHOOK_EVENTS = {"issues"}
SUPPORTED_ISSUE_ACTIONS = {"opened", "reopened"}


class GitHubIssueAdapter:
    def load_issue(self, path: str | Path) -> IssueRef:
        payload = self._load_json(path)
        return IssueRef(**payload)

    def load_issue_event(self, path: str | Path) -> IssueRef:
        payload = self._load_json(path)
        return self.issue_from_event_payload(payload)

    def load_issue_webhook(
        self,
        path: str | Path,
        *,
        event_name: str = "issues",
        delivery_id: str | None = None,
        signature: str | None = None,
        secret: str | None = None,
    ) -> tuple[IssueRef, GitHubWebhookContext]:
        payload, raw_body = self._load_json_with_raw_body(path)
        return self.issue_from_webhook_payload(
            payload,
            event_name=event_name,
            delivery_id=delivery_id,
            signature=signature,
            secret=secret,
            raw_body=raw_body,
        )

    def issue_from_event_payload(self, payload: dict) -> IssueRef:
        issue, _ = self.issue_from_webhook_payload(payload)
        return issue

    def issue_from_webhook_payload(
        self,
        payload: dict,
        *,
        event_name: str = "issues",
        delivery_id: str | None = None,
        signature: str | None = None,
        secret: str | None = None,
        raw_body: bytes | None = None,
    ) -> tuple[IssueRef, GitHubWebhookContext]:
        self._validate_event_name(event_name)
        action = payload.get("action")
        self._validate_action(action)

        signature_verified = False
        if signature is not None:
            if not secret:
                raise ValueError("Cannot verify GitHub webhook signature without a configured secret.")
            if raw_body is None:
                raise ValueError("Raw webhook body is required for signature verification.")
            signature_verified = self.verify_signature(raw_body, signature, secret)
            if not signature_verified:
                raise ValueError("GitHub webhook signature verification failed.")

        issue = self._issue_from_payload(payload)
        sender = payload.get("sender") or {}
        webhook = GitHubWebhookContext(
            event_name=event_name,
            action=action,
            delivery_id=delivery_id,
            sender_login=sender.get("login"),
            signature_verified=signature_verified,
        )
        return issue, webhook

    def build_pr_draft(self, task: PatchTask) -> PullRequestDraft:
        branch_name = (
            task.execution_result.prepared_branch_name
            if task.execution_result and task.execution_result.prepared_branch_name
            else f"fixflow/{task.id[:8]}-{task.issue.external_id.lower()}"
        )
        body_lines = [
            f"Issue: {task.issue.external_id}",
            "",
            f"Proposed branch: {branch_name}",
        ]

        if task.execution_result and task.execution_result.repository_provenance:
            provenance = task.execution_result.repository_provenance
            body_lines.extend(
                [
                    "",
                    "Repository provenance:",
                    f"- Provider: {provenance.provider}",
                    f"- Source: {provenance.source_kind}",
                    f"- Location: {provenance.source_location}",
                    f"- Ref: {provenance.requested_ref or 'not specified'}",
                    f"- Preparation mode: {provenance.preparation_mode}",
                    f"- Clone strategy: {provenance.clone_strategy}",
                    f"- Network clone allowed: {'yes' if provenance.network_clone_allowed else 'no'}",
                    f"- Credential env: {provenance.credential_env_var or 'not configured'}",
                    f"- Credential required: {'yes' if provenance.credential_required else 'no'}",
                    f"- Credential present: {'yes' if provenance.credential_present else 'no'}",
                ]
            )

        if task.execution_result and task.execution_result.prepared_commit:
            prepared_commit = task.execution_result.prepared_commit
            body_lines.extend(
                [
                    "",
                    "Prepared commit:",
                    f"- SHA: {prepared_commit.commit_sha}",
                    f"- Message: {prepared_commit.message}",
                    f"- Author: {prepared_commit.author_name} <{prepared_commit.author_email}>",
                    f"- Post-commit status: {prepared_commit.post_commit_git_status or 'clean'}",
                ]
            )

        if task.publication_result:
            publication_result = task.publication_result
            body_lines.extend(
                [
                    "",
                    "Published branch:",
                    f"- Provider: {publication_result.provider}",
                    f"- Remote: {publication_result.remote_url}",
                    f"- Branch: {publication_result.remote_branch}",
                    f"- Commit: {publication_result.published_commit_sha}",
                    f"- Credential env: {publication_result.credential_env_var or 'not configured'}",
                    f"- Credential required: {'yes' if publication_result.credential_required else 'no'}",
                    f"- Credential present: {'yes' if publication_result.credential_present else 'no'}",
                    f"- Push output: {publication_result.push_output or 'not captured'}",
                ]
            )

        if task.pull_request_result:
            pull_request_result = task.pull_request_result
            body_lines.extend(
                [
                    "",
                    "Published PR:",
                    f"- Provider: {pull_request_result.provider}",
                    f"- Repository: {pull_request_result.repository}",
                    f"- Mode: {pull_request_result.publication_mode}",
                    f"- External id: {pull_request_result.external_id}",
                    f"- URL: {pull_request_result.url}",
                    f"- Base branch: {pull_request_result.base_branch}",
                    f"- Head branch: {pull_request_result.head_branch}",
                    f"- Credential env: {pull_request_result.credential_env_var or 'not configured'}",
                    f"- Credential required: {'yes' if pull_request_result.credential_required else 'no'}",
                    f"- Credential present: {'yes' if pull_request_result.credential_present else 'no'}",
                    f"- Publication output: {pull_request_result.publication_output or 'not captured'}",
                ]
            )

        body_lines.extend(["", "Planned steps:"])
        for step in task.plan:
            body_lines.append(f"- {step.title}: {step.detail}")

        if task.execution_result and task.execution_result.patch_strategy:
            body_lines.extend(["", f"Patch strategy: {task.execution_result.patch_strategy}"])

        if task.execution_result and task.execution_result.diff_stats.files_changed:
            stats = task.execution_result.diff_stats
            body_lines.extend(
                [
                    "",
                    (
                        "Diff stats: "
                        f"{stats.files_changed} file(s) changed, +{stats.lines_added}/-{stats.lines_removed} lines"
                    ),
                ]
            )

        if task.execution_result and task.execution_result.git_diff_stat:
            body_lines.extend(["", "Git diff stat:", "```text", task.execution_result.git_diff_stat, "```"])

        if task.execution_result and task.execution_result.git_status:
            body_lines.extend(["", "Git status:", "```text", task.execution_result.git_status, "```"])

        if task.execution_result and task.execution_result.edits:
            body_lines.extend(["", "Edits:"])
            for edit in task.execution_result.edits:
                body_lines.append(
                    f"- {edit.path} [{edit.operation}, +{edit.lines_added}/-{edit.lines_removed}]: {edit.summary}"
                )

        if task.execution_result and task.execution_result.unified_diff:
            body_lines.extend([
                "",
                "Unified diff:",
                "```diff",
                task.execution_result.unified_diff,
                "```",
            ])

        return PullRequestDraft(
            title=f"Fix {task.issue.external_id}: {task.issue.title}",
            body="\n".join(body_lines),
            branch_name=branch_name,
        )

    def publish_pull_request(
        self,
        task: PatchTask,
        repository_source: RepositorySource,
    ) -> PullRequestPublicationResult:
        if task.publication_result is None:
            raise ValueError("PR publication requires a published branch.")
        if task.pr_draft is None:
            raise ValueError("PR publication requires a prepared PR draft.")
        if not repository_source.allow_pr_publication:
            raise ValueError(f"PR publication is disabled for repository source '{task.issue.repository}'.")

        mode = self._normalize_pr_publication_mode(repository_source.pr_publication_mode)
        credential_env_var, require_credential = self._resolve_pr_publication_credentials(repository_source)
        credential_present = bool(credential_env_var and os.getenv(credential_env_var))
        if require_credential and credential_env_var and not credential_present:
            raise ValueError(f"Missing required PR publication credential env var '{credential_env_var}'.")

        base_branch = repository_source.pr_base_branch or repository_source.repository_ref or task.issue.repository_ref or "main"
        head_branch = task.publication_result.remote_branch
        provider = repository_source.provider

        if mode == "record_only":
            return self._publish_pull_request_record_only(
                task,
                provider=provider,
                base_branch=base_branch,
                head_branch=head_branch,
                credential_env_var=credential_env_var,
                require_credential=require_credential,
                credential_present=credential_present,
            )
        return self._publish_pull_request_github_cli(
            task,
            provider=provider,
            base_branch=base_branch,
            head_branch=head_branch,
            credential_env_var=credential_env_var,
            require_credential=require_credential,
            credential_present=credential_present,
        )

    def verify_signature(self, raw_body: bytes, signature: str, secret: str) -> bool:
        if not signature.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def _publish_pull_request_record_only(
        self,
        task: PatchTask,
        *,
        provider: str,
        base_branch: str,
        head_branch: str,
        credential_env_var: str | None,
        require_credential: bool,
        credential_present: bool,
    ) -> PullRequestPublicationResult:
        external_id = f"FIXFLOW-PR-{task.id[:8].upper()}"
        url = self._build_record_only_pr_url(provider, task.issue.repository, external_id)
        output = (
            f"Recorded PR publication request for repository '{task.issue.repository}' "
            f"from '{head_branch}' into '{base_branch}'."
        )
        return PullRequestPublicationResult(
            provider=provider,
            repository=task.issue.repository,
            base_branch=base_branch,
            head_branch=head_branch,
            title=task.pr_draft.title,
            url=url,
            external_id=external_id,
            publication_mode="record_only",
            publication_output=output,
            credential_env_var=credential_env_var,
            credential_required=require_credential,
            credential_present=credential_present,
        )

    def _publish_pull_request_github_cli(
        self,
        task: PatchTask,
        *,
        provider: str,
        base_branch: str,
        head_branch: str,
        credential_env_var: str | None,
        require_credential: bool,
        credential_present: bool,
    ) -> PullRequestPublicationResult:
        if not provider.lower().startswith("github"):
            raise ValueError("github_cli PR publication requires a GitHub repository source provider.")
        if shutil.which("gh") is None:
            raise ValueError("GitHub CLI is required for github_cli PR publication.")

        body_file_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as body_file:
                body_file.write(task.pr_draft.body)
                body_file_path = body_file.name
            completed = subprocess.run(
                [
                    "gh",
                    "pr",
                    "create",
                    "--repo",
                    task.issue.repository,
                    "--base",
                    base_branch,
                    "--head",
                    head_branch,
                    "--title",
                    task.pr_draft.title,
                    "--body-file",
                    body_file_path,
                ],
                check=False,
                capture_output=True,
                text=True,
                env=self._build_github_cli_environment(credential_env_var),
            )
        finally:
            if body_file_path:
                Path(body_file_path).unlink(missing_ok=True)

        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown GitHub CLI PR publication error"
            raise ValueError(f"GitHub CLI PR publication failed for '{task.issue.repository}': {detail}")

        publication_output = "\n".join(
            line for line in [completed.stdout.strip(), completed.stderr.strip()] if line
        )
        url = self._extract_github_pr_url(publication_output)
        if not url:
            raise ValueError("GitHub CLI PR publication did not return a pull request URL.")
        external_id = url.rstrip("/").split("/")[-1]
        return PullRequestPublicationResult(
            provider=provider,
            repository=task.issue.repository,
            base_branch=base_branch,
            head_branch=head_branch,
            title=task.pr_draft.title,
            url=url,
            external_id=external_id,
            publication_mode="github_cli",
            publication_output=publication_output,
            credential_env_var=credential_env_var,
            credential_required=require_credential,
            credential_present=credential_present,
        )

    def _build_record_only_pr_url(self, provider: str, repository: str, external_id: str) -> str:
        provider_slug = provider.lower().replace(" ", "-")
        return f"record://{provider_slug}/{repository}/pulls/{external_id}"

    def _build_github_cli_environment(self, credential_env_var: str | None) -> dict[str, str]:
        env = os.environ.copy()
        if credential_env_var and credential_env_var in env and "GH_TOKEN" not in env:
            env["GH_TOKEN"] = env[credential_env_var]
        return env

    def _extract_github_pr_url(self, output: str) -> str | None:
        for token in output.replace("\r", "\n").split():
            if token.startswith("https://") and "/pull/" in token:
                return token.strip()
        return None

    def _resolve_pr_publication_credentials(self, repository_source: RepositorySource) -> tuple[str | None, bool]:
        credential_env_var = (
            repository_source.pr_credential_env_var
            or repository_source.publish_credential_env_var
            or repository_source.credential_env_var
        )
        require_credential = (
            repository_source.require_pr_credential
            or repository_source.require_publish_credential
            or repository_source.require_credential
        )
        return credential_env_var, require_credential

    def _normalize_pr_publication_mode(self, publication_mode: str | None) -> str:
        mode = (publication_mode or "record_only").strip().lower()
        if mode not in PR_PUBLICATION_MODES:
            allowed = ", ".join(PR_PUBLICATION_MODES)
            raise ValueError(f"Unsupported PR publication mode '{publication_mode}'. Allowed values: {allowed}.")
        return mode

    def _issue_from_payload(self, payload: dict) -> IssueRef:
        repository = payload.get("repository") or {}
        issue = payload.get("issue") or {}
        labels = [label.get("name", "") for label in issue.get("labels", []) if label.get("name")]
        repository_name = repository.get("full_name")
        issue_number = issue.get("number")
        title = issue.get("title")

        if not repository_name or issue_number is None or not title:
            raise ValueError("GitHub issue event payload is missing repository.full_name, issue.number, or issue.title.")

        description = issue.get("body") or ""
        severity = self._derive_severity(labels, title, description)
        return IssueRef(
            provider="github",
            repository=repository_name,
            external_id=f"GH-ISSUE-{issue_number}",
            title=title,
            description=description,
            severity=severity,
            labels=labels,
        )

    def _load_json(self, path: str | Path) -> dict:
        payload, _ = self._load_json_with_raw_body(path)
        return payload

    def _load_json_with_raw_body(self, path: str | Path) -> tuple[dict, bytes]:
        issue_path = Path(path)
        raw_body = issue_path.read_bytes()
        return json.loads(raw_body.decode("utf-8-sig")), raw_body

    def _validate_event_name(self, event_name: str) -> None:
        if event_name not in SUPPORTED_WEBHOOK_EVENTS:
            raise ValueError(
                f"Unsupported GitHub webhook event '{event_name}'. Supported events: {sorted(SUPPORTED_WEBHOOK_EVENTS)}."
            )

    def _validate_action(self, action: str | None) -> None:
        if action not in SUPPORTED_ISSUE_ACTIONS:
            raise ValueError(
                f"Unsupported GitHub issues action '{action}'. Supported actions: {sorted(SUPPORTED_ISSUE_ACTIONS)}."
            )

    def _derive_severity(self, labels: list[str], title: str, description: str) -> str:
        normalized_labels = {label.lower() for label in labels}
        normalized_text = f"{title} {description}".lower()

        severity_markers = {
            "critical": ["critical", "severity:critical", "sev:critical"],
            "high": ["high", "severity:high", "sev:high"],
            "medium": ["medium", "severity:medium", "sev:medium"],
            "low": ["low", "severity:low", "sev:low"],
        }
        for severity, markers in severity_markers.items():
            if any(marker in normalized_labels for marker in markers):
                return severity

        if "sql-injection" in normalized_labels or "sql injection" in normalized_text:
            return "high"
        if "security" in normalized_labels or "dependency-upgrade" in normalized_labels:
            return "medium"
        return "medium"

