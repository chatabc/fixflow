import hashlib
import hmac
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path
from uuid import uuid4

from fixflow.domain.models import IssueRef, RepositorySource, TaskState
from fixflow.services.task_service import TaskService


class TaskServiceTests(unittest.TestCase):
    def test_demo_flow_reaches_completed_and_persists_artifacts(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.demo(Path("samples/issues/sql_injection.json"))

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertTrue(service.store.exists(task.id))
        self.assertIsNone(task.repository_source)
        self.assertIsNotNone(task.workspace_path)
        self.assertIsNotNone(task.pr_draft)
        self.assertIsNotNone(task.execution_result)
        self.assertEqual(task.execution_result.return_code, 0)
        self.assertTrue(task.execution_result.changed_files)
        self.assertEqual(task.execution_result.patch_strategy, "sql_injection_parameterization")
        self.assertEqual(task.execution_result.changed_files, ["app/search.py"])
        self.assertEqual(task.execution_result.prepared_branch_name, task.pr_draft.branch_name)
        self.assertEqual(
            [edit.operation for edit in task.execution_result.edits],
            ["delete_text", "delete_text", "insert_after"],
        )
        self.assertEqual(task.execution_result.diff_stats.files_changed, 1)
        self.assertEqual(task.execution_result.diff_stats.lines_added, 2)
        self.assertEqual(task.execution_result.diff_stats.lines_removed, 2)
        self.assertIsNotNone(task.execution_result.prepared_commit)
        self.assertEqual(len(task.execution_result.prepared_commit.commit_sha), 40)
        self.assertTrue(task.execution_result.prepared_commit.message.startswith("fixflow: resolve"))
        self.assertEqual(task.execution_result.prepared_commit.post_commit_git_status, "")
        self.assertEqual(task.execution_result.repository_provenance.provider, "inline")
        self.assertEqual(task.execution_result.repository_provenance.source_kind, "inline_local_path")
        self.assertEqual(task.execution_result.repository_provenance.preparation_mode, "local_directory_copy")
        self.assertIn("--- a/app/search.py", task.execution_result.unified_diff)
        self.assertIn("+++ b/app/search.py", task.execution_result.unified_diff)
        combined_output = task.execution_result.stdout + task.execution_result.stderr
        self.assertIn("OK", combined_output)
        repo_copy = Path(task.execution_result.prepared_repository_path)
        patched_source = (repo_copy / "app" / "search.py").read_text(encoding="utf-8")
        original_source = Path("fixtures/repos/demo_api/app/search.py").read_text(encoding="utf-8")
        self.assertTrue((repo_copy / ".git").exists())
        self.assertIn("app/search.py", task.execution_result.git_status)
        self.assertIn("app/search.py", task.execution_result.git_diff_stat)
        self.assertIn("%s", patched_source)
        self.assertIn("{username}", original_source)
        self.assertIn("Proposed branch:", task.pr_draft.body)
        self.assertIn("Repository provenance:", task.pr_draft.body)
        self.assertIn("Provider: inline", task.pr_draft.body)
        self.assertIn("Preparation mode: local_directory_copy", task.pr_draft.body)
        self.assertIn("Git status:", task.pr_draft.body)
        self.assertIn("Git diff stat:", task.pr_draft.body)
        self.assertIn("Diff stats: 1 file(s) changed, +2/-2 lines", task.pr_draft.body)
        self.assertIn("[insert_after, +2/-0]", task.pr_draft.body)
        self.assertIn("```diff", task.pr_draft.body)
        self.assertIn("Prepared commit:", task.pr_draft.body)
        self.assertIn(task.execution_result.prepared_commit.commit_sha, task.pr_draft.body)
        self.assertEqual(self._git_output(repo_copy, ["rev-parse", "HEAD"]), task.execution_result.prepared_commit.commit_sha)
        self.assertTrue(task.pr_draft.branch_name.startswith("fixflow/"))

    def test_dependency_issue_uses_dependency_patch_strategy(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.create_task_from_issue_file(Path("samples/issues/dependency_upgrade.json"))
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertEqual(task.execution_result.patch_strategy, "dependency_version_upgrade")
        self.assertEqual(task.execution_result.edits[0].path, "requirements.txt")
        self.assertEqual(task.execution_result.edits[0].operation, "replace_pattern")
        self.assertEqual(task.execution_result.diff_stats.files_changed, 1)
        self.assertEqual(task.execution_result.diff_stats.lines_added, 1)
        self.assertEqual(task.execution_result.diff_stats.lines_removed, 1)
        self.assertEqual(task.execution_result.repository_provenance.source_kind, "inline_local_path")
        self.assertIsNotNone(task.execution_result.prepared_commit)
        self.assertIn("requests==2.25.0", task.execution_result.edits[0].before_text)
        self.assertIn("requests==2.31.0", task.execution_result.edits[0].after_text)
        self.assertIn("--- a/requirements.txt", task.execution_result.unified_diff)
        self.assertIn("requirements.txt", task.execution_result.git_status)
        patched_requirements = Path(task.execution_result.prepared_repository_path) / "requirements.txt"
        requirements_text = patched_requirements.read_text(encoding="utf-8")
        self.assertIn("requests==2.31.0", requirements_text)
        self.assertNotIn("requests==2.25.0", requirements_text)

    def test_github_issue_event_file_creates_task_via_registered_source(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        source_repo = self._create_git_source_repo(run_root / "source-repo", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        secret = "topsecret"
        signature = self._build_signature(payload_path.read_bytes(), secret)

        service = TaskService(run_root)
        source = RepositorySource(
            repository="acme/demo-api",
            provider="github-demo",
            repository_clone_url=str(source_repo.resolve()),
            repository_ref="main",
            notes="Local mirrored repository source for demo execution.",
        )
        service.register_repository_source(source)

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-421",
            signature=signature,
            secret=secret,
        )

        self.assertEqual(task.issue.external_id, "GH-ISSUE-421")
        self.assertEqual(task.issue.severity, "high")
        self.assertEqual(task.issue.repository_clone_url, str(source_repo.resolve()))
        self.assertIsNotNone(task.repository_source)
        self.assertEqual(task.repository_source.provider, "github-demo")
        delivery = service.get_delivery_record("delivery-421")
        self.assertEqual(delivery.task_id, task.id)
        self.assertEqual(delivery.attempt_count, 1)
        self.assertEqual(delivery.conflict_count, 0)
        audit_events = service.audit_history(task.id)
        webhook_event = next(event for event in audit_events if event["action"] == "task.webhook_received")
        self.assertEqual(webhook_event["actor"], "security-bot")
        self.assertIn("delivery 'delivery-421'", webhook_event["detail"])
        self.assertIn("sender 'security-bot'", webhook_event["detail"])
        self.assertIn("signature verified", webhook_event["detail"])
        resolved_event = next(event for event in audit_events if event["action"] == "task.repository_source_resolved")
        self.assertIn("provider 'github-demo'", resolved_event["detail"])
        self.assertIn("ref 'main'", resolved_event["detail"])
        recorded_event = next(event for event in audit_events if event["action"] == "task.webhook_delivery_recorded")
        self.assertIn("delivery-421", recorded_event["detail"])

        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertEqual(task.execution_result.repository_provenance.provider, "github-demo")
        self.assertEqual(task.execution_result.repository_provenance.source_kind, "registered_clone_url")
        self.assertEqual(task.execution_result.repository_provenance.preparation_mode, "local_git_copy")
        self.assertIsNotNone(task.execution_result.prepared_commit)
        self.assertIn("branch 'fixflow/", task.execution_result.validation_summary)
        self.assertIn("app/search.py", task.execution_result.git_status)
        self.assertIn("Provider: github-demo", task.pr_draft.body)
        self.assertIn("Preparation mode: local_git_copy", task.pr_draft.body)
        audit_events = service.audit_history(task.id)
        prepared_event = next(event for event in audit_events if event["action"] == "task.repository_prepared")
        committed_event = next(event for event in audit_events if event["action"] == "task.committed")
        self.assertIn("provider 'github-demo'", prepared_event["detail"])
        self.assertIn("using local_git_copy", prepared_event["detail"])
        self.assertIn(task.execution_result.prepared_commit.commit_sha[:12], committed_event["detail"])

    def test_registered_git_clone_strategy_uses_git_clone_preparation_mode(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        source_repo = self._create_git_source_repo(run_root / "source-repo-git-clone", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=str(source_repo.resolve()),
                repository_ref="main",
                clone_strategy="git_clone",
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-git-clone-1",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertIn(task.execution_result.repository_provenance.preparation_mode, {"git_clone", "local_git_clone_fallback"})
        self.assertEqual(task.execution_result.repository_provenance.clone_strategy, "git_clone")
        self.assertFalse(task.execution_result.repository_provenance.network_clone_allowed)
        self.assertIn("Clone strategy: git_clone", task.pr_draft.body)
        self.assertIn("Network clone allowed: no", task.pr_draft.body)
        prepared_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.repository_prepared")
        self.assertIn("clone strategy 'git_clone'", prepared_event["detail"])

    def test_registered_remote_clone_is_blocked_when_network_clone_disabled(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/remote-demo",
                provider="github-managed",
                repository_clone_url="https://example.com/acme/demo-api.git",
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=False,
            )
        )
        task = service.create_from_issue(
            IssueRef(
                provider="github",
                repository="acme/remote-demo",
                external_id="GHSA-remote-clone",
                title="Remote clone policy test",
                description="This task verifies that network clone boundaries are enforced.",
                severity="high",
            )
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        self.assertEqual(task.state, TaskState.FAILED)
        failed_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.failed")
        self.assertIn("Network clone is disabled", failed_event["detail"])

    def test_registered_clone_url_template_renders_local_clone_source(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        source_repo = self._create_git_source_repo(run_root / "sources" / "acme" / "demo-api", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        template = str((run_root / "sources" / "{repository_owner}" / "{repository_name}").resolve())

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                clone_url_template=template,
                repository_ref="main",
                clone_strategy="git_clone",
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-template-1",
            signature=signature,
            secret="topsecret",
        )

        self.assertEqual(task.issue.repository_clone_url, str(source_repo.resolve()))
        resolved_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.repository_source_resolved")
        self.assertIn("clone URL template", resolved_event["detail"])
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertIn(task.execution_result.repository_provenance.preparation_mode, {"git_clone", "local_git_clone_fallback"})
        self.assertEqual(task.execution_result.repository_provenance.source_location, str(source_repo.resolve()))
        self.assertEqual(task.execution_result.repository_provenance.clone_strategy, "git_clone")
        self.assertIsNone(task.execution_result.repository_provenance.credential_env_var)
        self.assertFalse(task.execution_result.repository_provenance.credential_required)
        self.assertFalse(task.execution_result.repository_provenance.credential_present)
        self.assertIn("Credential env: not configured", task.pr_draft.body)

    def test_registered_remote_clone_template_requires_credential_env(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        secret = "topsecret"
        original_token = os.environ.pop("FIXFLOW_GITHUB_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    clone_url_template="https://example.com/{repository}.git",
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    credential_env_var="FIXFLOW_GITHUB_TOKEN",
                    require_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-credential-1",
                signature=signature,
                secret=secret,
            )
            self.assertEqual(task.issue.repository_clone_url, "https://example.com/acme/demo-api.git")
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
        finally:
            if original_token is not None:
                os.environ["FIXFLOW_GITHUB_TOKEN"] = original_token

        self.assertEqual(task.state, TaskState.FAILED)
        failed_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.failed")
        self.assertIn("Missing required credential env var 'FIXFLOW_GITHUB_TOKEN'", failed_event["detail"])

    def test_publish_task_pushes_prepared_branch_to_configured_remote(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "demo-api.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=bare_remote.resolve().as_uri(),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=True,
                allow_branch_push=True,
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-publish-1",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        task = service.publish_task(task.id)

        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertIsNotNone(task.publication_result)
        self.assertEqual(task.publication_result.remote_branch, task.execution_result.prepared_branch_name)
        self.assertEqual(task.publication_result.published_commit_sha, task.execution_result.prepared_commit.commit_sha)
        remote_sha = self._git_bare_output(
            bare_remote,
            ["rev-parse", f"refs/heads/{task.execution_result.prepared_branch_name}"],
        )
        self.assertEqual(remote_sha, task.execution_result.prepared_commit.commit_sha)
        self.assertIn("Published branch:", task.pr_draft.body)
        self.assertIn(task.publication_result.remote_branch, task.pr_draft.body)
        queue_item = next(item for item in service.review_queue([TaskState.PR_READY.value]) if item["task_id"] == task.id)
        self.assertTrue(queue_item["branch_published"])
        self.assertIn("branch_published", queue_item["attention_flags"])
        self.assertNotIn("publication_pending", queue_item["attention_flags"])
        packet = service.review_packet(task.id)
        self.assertTrue(packet["summary"]["branch_published"])
        self.assertEqual(packet["summary"]["published_commit_sha"], task.publication_result.published_commit_sha)
        published_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.published")
        self.assertIn(task.publication_result.published_commit_sha[:12], published_event["detail"])

    def test_publish_task_requires_publication_credential_when_configured(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "credential-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PUSH_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    publish_credential_env_var="FIXFLOW_PUSH_TOKEN",
                    require_publish_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-publish-credential-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            with self.assertRaises(ValueError):
                service.publish_task(task.id)
        finally:
            if original_token is not None:
                os.environ["FIXFLOW_PUSH_TOKEN"] = original_token

        task = service.get_task(task.id)
        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertIsNone(task.publication_result)
        failed_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.publish_failed")
        self.assertIn("FIXFLOW_PUSH_TOKEN", failed_event["detail"])
        queue_item = next(item for item in service.review_queue([TaskState.PR_READY.value]) if item["task_id"] == task.id)
        self.assertEqual(queue_item["publication_status"], "failed")
        self.assertEqual(queue_item["publication_attempt_count"], 1)
        self.assertEqual(queue_item["publication_failure_count"], 1)
        self.assertEqual(queue_item["publication_failure_category"], "credential_missing")
        self.assertEqual(queue_item["publication_next_action_key"], "configure_publication_credential")
        self.assertIn("configured branch publication credential", queue_item["publication_next_action"])
        self.assertEqual(queue_item["publication_run_state_key"], "fix_then_run")
        self.assertIn("Resolve branch publication blockers", queue_item["publication_run_state"])
        self.assertTrue(queue_item["publication_retry_ready"])
        self.assertTrue(queue_item["needs_attention"])
        self.assertIn("publication_failed", queue_item["attention_flags"])
        self.assertEqual(queue_item["latest_publication_failure"]["detail"], failed_event["detail"])
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["publication_status"], "failed")
        self.assertEqual(packet["summary"]["publication_attempt_count"], 1)
        self.assertEqual(packet["summary"]["publication_failure_count"], 1)
        self.assertEqual(packet["summary"]["publication_failure_category"], "credential_missing")
        self.assertEqual(packet["summary"]["publication_next_action_key"], "configure_publication_credential")
        self.assertIn("configured branch publication credential", packet["summary"]["publication_next_action"])
        self.assertEqual(packet["summary"]["publication_run_state_key"], "fix_then_run")
        self.assertTrue(packet["summary"]["publication_retry_ready"])
        self.assertEqual(packet["summary"]["latest_publication_failure"]["detail"], failed_event["detail"])

    def test_publication_preflight_blocks_missing_credential_before_publish(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "publish-preflight-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PUSH_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    publish_credential_env_var="FIXFLOW_PUSH_TOKEN",
                    require_publish_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-publish-preflight-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            preflight = service.publication_preflight(task.id)
        finally:
            if original_token is None:
                os.environ.pop("FIXFLOW_PUSH_TOKEN", None)
            else:
                os.environ["FIXFLOW_PUSH_TOKEN"] = original_token

        self.assertEqual(preflight["status"], "blocked")
        self.assertEqual(preflight["failure_category"], "credential_missing")
        self.assertEqual(preflight["next_action_key"], "configure_publication_credential")
        self.assertFalse(preflight["can_publish"])
        queue_item = next(item for item in service.review_queue([TaskState.PR_READY.value]) if item["task_id"] == task.id)
        self.assertEqual(queue_item["publication_status"], "pending")
        self.assertEqual(queue_item["publication_preflight_status"], "blocked")
        self.assertEqual(queue_item["publication_failure_category"], "credential_missing")
        self.assertEqual(queue_item["publication_next_action_key"], "configure_publication_credential")
        self.assertEqual(queue_item["publication_run_state_key"], "fix_then_run")
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["publication_preflight_status"], "blocked")
        self.assertEqual(packet["summary"]["publication_failure_category"], "credential_missing")
        self.assertEqual(packet["summary"]["publication_next_action_key"], "configure_publication_credential")
        self.assertEqual(packet["summary"]["publication_run_state_key"], "fix_then_run")
        self.assertEqual(packet["publication_preflight"]["failure_category"], "credential_missing")

    def test_pr_publication_preflight_blocks_missing_credential_before_publish(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "pr-preflight-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PR_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    allow_pr_publication=True,
                    pr_publication_mode="record_only",
                    pr_credential_env_var="FIXFLOW_PR_TOKEN",
                    require_pr_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-pr-preflight-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            task = service.publish_task(task.id)
            preflight = service.pr_publication_preflight(task.id)
        finally:
            if original_token is None:
                os.environ.pop("FIXFLOW_PR_TOKEN", None)
            else:
                os.environ["FIXFLOW_PR_TOKEN"] = original_token

        self.assertEqual(preflight["status"], "blocked")
        self.assertEqual(preflight["failure_category"], "credential_missing")
        self.assertEqual(preflight["next_action_key"], "configure_pr_publication_credential")
        self.assertFalse(preflight["can_publish"])
        queue_item = next(item for item in service.review_queue([TaskState.PR_READY.value]) if item["task_id"] == task.id)
        self.assertEqual(queue_item["pr_publication_status"], "pending")
        self.assertEqual(queue_item["pr_publication_preflight_status"], "blocked")
        self.assertEqual(queue_item["pr_publication_failure_category"], "credential_missing")
        self.assertEqual(queue_item["pr_publication_next_action_key"], "configure_pr_publication_credential")
        self.assertEqual(queue_item["pr_publication_run_state_key"], "fix_then_run")
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["pr_publication_preflight_status"], "blocked")
        self.assertEqual(packet["summary"]["pr_publication_failure_category"], "credential_missing")
        self.assertEqual(packet["summary"]["pr_publication_next_action_key"], "configure_pr_publication_credential")
        self.assertEqual(packet["summary"]["pr_publication_run_state_key"], "fix_then_run")
        self.assertEqual(packet["pr_publication_preflight"]["failure_category"], "credential_missing")

    def test_publication_doctor_exposes_commands_and_steps_for_missing_credential(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "publish-doctor-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PUSH_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    publish_credential_env_var="FIXFLOW_PUSH_TOKEN",
                    require_publish_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-publish-doctor-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            doctor = service.publication_doctor(task.id)
        finally:
            if original_token is None:
                os.environ.pop("FIXFLOW_PUSH_TOKEN", None)
            else:
                os.environ["FIXFLOW_PUSH_TOKEN"] = original_token

        self.assertEqual(doctor["status"], "blocked")
        self.assertEqual(doctor["next_action_key"], "configure_publication_credential")
        self.assertIn(f"python -m fixflow publish-check {task.id}", doctor["recommended_commands"])
        self.assertTrue(any("FIXFLOW_PUSH_TOKEN" in step for step in doctor["remediation_steps"]))
        packet = service.review_packet(task.id)
        self.assertEqual(packet["publication_doctor"]["next_action_key"], "configure_publication_credential")
        self.assertGreaterEqual(packet["summary"]["publication_doctor_command_count"], 1)

    def test_pr_publication_doctor_suggests_publish_command_when_ready(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "pr-doctor-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=bare_remote.resolve().as_uri(),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=True,
                allow_branch_push=True,
                allow_pr_publication=True,
                pr_publication_mode="record_only",
                pr_base_branch="main",
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-pr-doctor-1",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        task = service.publish_task(task.id)
        doctor = service.pr_publication_doctor(task.id)

        self.assertEqual(doctor["status"], "ready")
        self.assertEqual(doctor["next_action_key"], "publish_pull_request")
        self.assertIn(f"python -m fixflow publish-pr-check {task.id}", doctor["recommended_commands"])
        self.assertIn(f"python -m fixflow publish-pr {task.id}", doctor["recommended_commands"])
        self.assertTrue(any("publish the pull request" in step.lower() for step in doctor["remediation_steps"]))
        packet = service.review_packet(task.id)
        self.assertEqual(packet["pr_publication_doctor"]["next_action_key"], "publish_pull_request")
        self.assertGreaterEqual(packet["summary"]["pr_publication_doctor_command_count"], 1)

    def test_publication_doctor_reports_local_target_probe_when_branch_ready(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "publish-doctor-live-target.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=bare_remote.resolve().as_uri(),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=True,
                allow_branch_push=True,
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-publish-doctor-live-target",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        doctor = service.publication_doctor(task.id)

        target_probe = next(probe for probe in doctor["live_probes"] if probe["key"] == "local_publication_target")
        self.assertEqual(doctor["status"], "ready")
        self.assertEqual(doctor["live_probe_failure_count"], 0)
        self.assertEqual(target_probe["status"], "pass")
        self.assertIn("git repository", target_probe["detail"])

    def test_pr_publication_doctor_reports_github_cli_auth_probe_failure(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "pr-doctor-gh-auth.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=bare_remote.resolve().as_uri(),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=True,
                allow_branch_push=True,
                allow_pr_publication=True,
                pr_publication_mode="github_cli",
                pr_base_branch="main",
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-pr-doctor-gh-auth",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        task = service.publish_task(task.id)

        original_which = shutil.which

        def fake_which(name: str):
            if name == "gh":
                return "gh"
            return original_which(name)

        def fake_run(command, **kwargs):
            if command[:3] == ["gh", "auth", "status"]:
                return subprocess.CompletedProcess(command, 1, stdout="", stderr="not logged in")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        with patch("fixflow.services.task_service.shutil.which", side_effect=fake_which):
            with patch("fixflow.services.task_service.subprocess.run", side_effect=fake_run):
                doctor = service.pr_publication_doctor(task.id)
                packet = service.review_packet(task.id)
                filtered_queue = service.review_queue(pr_publication_doctor_action="verify_github_repo_access")
                run_state_queue = service.review_queue(pr_publication_run_state="fix_then_run")
                filtered_queue = service.review_queue(pr_publication_doctor_action="authenticate_github_cli")

        auth_probe = next(probe for probe in doctor["live_probes"] if probe["key"] == "gh_auth_status")
        self.assertEqual(doctor["status"], "ready")
        self.assertEqual(doctor["live_probe_failure_count"], 1)
        self.assertEqual(doctor["doctor_action_key"], "authenticate_github_cli")
        self.assertIn("Authenticate GitHub CLI", doctor["doctor_action"])
        self.assertEqual(auth_probe["status"], "fail")
        self.assertIn("not logged in", auth_probe["detail"])
        self.assertIn("gh auth status", doctor["recommended_commands"])
        self.assertIn("live diagnostics found 1 issue", doctor["summary"])
        self.assertEqual(packet["summary"]["pr_publication_doctor_probe_failure_count"], 1)
        self.assertEqual(packet["summary"]["pr_publication_doctor_action_key"], "authenticate_github_cli")
        self.assertEqual(packet["summary"]["pr_publication_run_state_key"], "fix_then_run")
        self.assertEqual([item["task_id"] for item in filtered_queue], [task.id])
        self.assertEqual([item["task_id"] for item in run_state_queue], [task.id])

    def test_publication_doctor_reports_remote_target_probe_failure_when_remote_is_unreachable(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        task.repository_source = RepositorySource(
            repository="acme/demo-api",
            provider="github-managed",
            repository_clone_url="https://example.invalid/acme/demo-api.git",
            repository_ref="main",
            allow_branch_push=True,
        )
        service.store.save(task)
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        original_run = subprocess.run

        def fake_run(command, **kwargs):
            if command[:3] == ["git", "ls-remote", "--heads"]:
                return subprocess.CompletedProcess(command, 128, stdout="", stderr="Could not resolve host: example.invalid")
            return original_run(command, **kwargs)

        with patch("fixflow.services.task_service.subprocess.run", side_effect=fake_run):
            doctor = service.publication_doctor(task.id)
            packet = service.review_packet(task.id)
            run_state_queue = service.review_queue(publication_run_state="fix_then_run")

        remote_probe = next(probe for probe in doctor["live_probes"] if probe["key"] == "remote_publication_target")
        self.assertEqual(doctor["status"], "ready")
        self.assertEqual(doctor["live_probe_failure_count"], 1)
        self.assertEqual(doctor["doctor_action_key"], "verify_remote_publication_target")
        self.assertIn("Verify the remote publication target", doctor["doctor_action"])
        self.assertEqual(remote_probe["status"], "fail")
        self.assertIn("Could not resolve host", remote_probe["detail"])
        self.assertIn("git ls-remote --heads https://example.invalid/acme/demo-api.git HEAD", doctor["recommended_commands"])
        self.assertIn("live diagnostics found 1 issue", doctor["summary"])
        self.assertEqual(packet["summary"]["publication_doctor_probe_failure_count"], 1)
        self.assertEqual(packet["summary"]["publication_doctor_action_key"], "verify_remote_publication_target")
        self.assertEqual(packet["summary"]["publication_run_state_key"], "fix_then_run")
        self.assertEqual([item["task_id"] for item in run_state_queue], [task.id])
        self.assertEqual(
            [item["task_id"] for item in service.review_queue(publication_doctor_action="verify_remote_publication_target")],
            [task.id],
        )

    def test_pr_publication_doctor_reports_github_cli_repo_access_probe_failure(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "pr-doctor-gh-repo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=bare_remote.resolve().as_uri(),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=True,
                allow_branch_push=True,
                allow_pr_publication=True,
                pr_publication_mode="github_cli",
                pr_base_branch="main",
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-pr-doctor-gh-repo",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        task = service.publish_task(task.id)

        original_which = shutil.which

        def fake_which(name: str):
            if name == "gh":
                return "gh"
            return original_which(name)

        original_run = subprocess.run

        def fake_run(command, **kwargs):
            if command[:3] == ["gh", "auth", "status"]:
                return subprocess.CompletedProcess(command, 0, stdout="Logged in to github.com as demo", stderr="")
            if command[:3] == ["gh", "repo", "view"]:
                return subprocess.CompletedProcess(command, 1, stdout="", stderr="HTTP 403: Resource not accessible by integration")
            return original_run(command, **kwargs)

        with patch("fixflow.services.task_service.shutil.which", side_effect=fake_which):
            with patch("fixflow.services.task_service.subprocess.run", side_effect=fake_run):
                doctor = service.pr_publication_doctor(task.id)
                packet = service.review_packet(task.id)
                filtered_queue = service.review_queue(pr_publication_doctor_action="verify_github_repo_access")
                run_state_queue = service.review_queue(pr_publication_run_state="fix_then_run")

        repo_probe = next(probe for probe in doctor["live_probes"] if probe["key"] == "gh_repo_access")
        self.assertEqual(doctor["status"], "ready")
        self.assertEqual(doctor["live_probe_failure_count"], 1)
        self.assertEqual(doctor["doctor_action_key"], "verify_github_repo_access")
        self.assertIn("Verify GitHub CLI repository access", doctor["doctor_action"])
        self.assertEqual(repo_probe["status"], "fail")
        self.assertIn("Resource not accessible", repo_probe["detail"])
        self.assertIn("gh repo view acme/demo-api --json nameWithOwner", doctor["recommended_commands"])
        self.assertIn("live diagnostics found 1 issue", doctor["summary"])
        self.assertEqual(packet["summary"]["pr_publication_doctor_probe_failure_count"], 1)
        self.assertEqual(packet["summary"]["pr_publication_doctor_action_key"], "verify_github_repo_access")
        self.assertEqual(packet["summary"]["pr_publication_run_state_key"], "fix_then_run")
        self.assertEqual([item["task_id"] for item in filtered_queue], [task.id])
        self.assertEqual([item["task_id"] for item in run_state_queue], [task.id])

    def test_publish_pull_request_records_provider_result_after_branch_publication(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "pr-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=bare_remote.resolve().as_uri(),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_network_clone=True,
                allow_branch_push=True,
                allow_pr_publication=True,
                pr_publication_mode="record_only",
                pr_base_branch="main",
            )
        )

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-pr-publish-1",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        task = service.publish_task(task.id)
        task = service.publish_pull_request(task.id)

        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertIsNotNone(task.pull_request_result)
        self.assertEqual(task.pull_request_result.head_branch, task.publication_result.remote_branch)
        self.assertEqual(task.pull_request_result.base_branch, "main")
        self.assertEqual(task.pull_request_result.publication_mode, "record_only")
        self.assertTrue(task.pull_request_result.url.startswith("record://"))
        self.assertIn("Published PR:", task.pr_draft.body)
        self.assertIn(task.pull_request_result.external_id, task.pr_draft.body)
        queue_item = next(item for item in service.review_queue([TaskState.PR_READY.value]) if item["task_id"] == task.id)
        self.assertTrue(queue_item["pr_published"])
        self.assertEqual(queue_item["published_pr_url"], task.pull_request_result.url)
        self.assertIn("pr_published", queue_item["attention_flags"])
        self.assertNotIn("pr_publication_pending", queue_item["attention_flags"])
        packet = service.review_packet(task.id)
        self.assertTrue(packet["summary"]["pr_published"])
        self.assertEqual(packet["summary"]["published_pr_url"], task.pull_request_result.url)
        published_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.pr_published")
        self.assertIn(task.pull_request_result.external_id, published_event["detail"])

    def test_publish_pull_request_requires_pr_credential_when_configured(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "pr-credential-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PR_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    allow_pr_publication=True,
                    pr_credential_env_var="FIXFLOW_PR_TOKEN",
                    require_pr_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-pr-publish-credential-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            task = service.publish_task(task.id)
            with self.assertRaises(ValueError):
                service.publish_pull_request(task.id)
        finally:
            if original_token is not None:
                os.environ["FIXFLOW_PR_TOKEN"] = original_token

        task = service.get_task(task.id)
        self.assertEqual(task.state, TaskState.PR_READY)
        self.assertIsNone(task.pull_request_result)
        failed_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.pr_publish_failed")
        self.assertIn("FIXFLOW_PR_TOKEN", failed_event["detail"])
        queue_item = next(item for item in service.review_queue([TaskState.PR_READY.value]) if item["task_id"] == task.id)
        self.assertEqual(queue_item["pr_publication_status"], "failed")
        self.assertEqual(queue_item["pr_publication_attempt_count"], 1)
        self.assertEqual(queue_item["pr_publication_failure_count"], 1)
        self.assertEqual(queue_item["pr_publication_failure_category"], "credential_missing")
        self.assertEqual(queue_item["pr_publication_next_action_key"], "configure_pr_publication_credential")
        self.assertIn("configured PR publication credential", queue_item["pr_publication_next_action"])
        self.assertTrue(queue_item["pr_publication_retry_ready"])
        self.assertTrue(queue_item["needs_attention"])
        self.assertIn("pr_publication_failed", queue_item["attention_flags"])
        self.assertEqual(queue_item["latest_pr_publication_failure"]["detail"], failed_event["detail"])
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["pr_publication_status"], "failed")
        self.assertEqual(packet["summary"]["pr_publication_attempt_count"], 1)
        self.assertEqual(packet["summary"]["pr_publication_failure_count"], 1)
        self.assertEqual(packet["summary"]["pr_publication_failure_category"], "credential_missing")
        self.assertEqual(packet["summary"]["pr_publication_next_action_key"], "configure_pr_publication_credential")
        self.assertIn("configured PR publication credential", packet["summary"]["pr_publication_next_action"])
        self.assertTrue(packet["summary"]["pr_publication_retry_ready"])
        self.assertEqual(packet["summary"]["latest_pr_publication_failure"]["detail"], failed_event["detail"])
    def test_retry_publish_task_records_retry_request_and_succeeds_after_fix(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "retry-publish-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PUSH_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    publish_credential_env_var="FIXFLOW_PUSH_TOKEN",
                    require_publish_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-retry-publish-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            with self.assertRaises(ValueError):
                service.publish_task(task.id)

            os.environ["FIXFLOW_PUSH_TOKEN"] = "retry-token"
            task = service.retry_publish_task(task.id, note="Configured push credential and retrying.")
        finally:
            if original_token is None:
                os.environ.pop("FIXFLOW_PUSH_TOKEN", None)
            else:
                os.environ["FIXFLOW_PUSH_TOKEN"] = original_token

        self.assertIsNotNone(task.publication_result)
        retry_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.publish_retry_requested")
        self.assertEqual(retry_event["actor"], "publisher")
        self.assertIn("Configured push credential and retrying.", retry_event["detail"])
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["publication_status"], "published")
        self.assertEqual(packet["summary"]["publication_attempt_count"], 2)
        self.assertEqual(packet["summary"]["publication_retry_request_count"], 1)
        self.assertFalse(packet["summary"]["publication_retry_ready"])
        self.assertEqual(packet["summary"]["publication_next_action_key"], "none")
        self.assertEqual(packet["summary"]["latest_publication_retry_request"]["actor"], "publisher")

    def test_retry_publish_pull_request_records_retry_request_and_succeeds_after_fix(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        bare_remote = self._create_bare_remote_repo(run_root / "retry-pr-demo.git", Path("fixtures/repos/demo_api"))
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        original_token = os.environ.pop("FIXFLOW_PR_TOKEN", None)

        try:
            service = TaskService(run_root)
            service.register_repository_source(
                RepositorySource(
                    repository="acme/demo-api",
                    provider="github-managed",
                    repository_clone_url=bare_remote.resolve().as_uri(),
                    repository_ref="main",
                    clone_strategy="git_clone",
                    allow_network_clone=True,
                    allow_branch_push=True,
                    allow_pr_publication=True,
                    pr_publication_mode="record_only",
                    pr_credential_env_var="FIXFLOW_PR_TOKEN",
                    require_pr_credential=True,
                )
            )

            task = service.create_task_from_github_issue_event_file(
                payload_path,
                delivery_id="delivery-retry-pr-publish-1",
                signature=signature,
                secret="topsecret",
            )
            task = service.approve_task(task.id)
            task = service.execute_task(task.id)
            task = service.publish_task(task.id)
            with self.assertRaises(ValueError):
                service.publish_pull_request(task.id)

            os.environ["FIXFLOW_PR_TOKEN"] = "retry-pr-token"
            task = service.retry_publish_pull_request(task.id, note="Configured PR credential and retrying.")
        finally:
            if original_token is None:
                os.environ.pop("FIXFLOW_PR_TOKEN", None)
            else:
                os.environ["FIXFLOW_PR_TOKEN"] = original_token

        self.assertIsNotNone(task.pull_request_result)
        retry_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.pr_publish_retry_requested")
        self.assertEqual(retry_event["actor"], "publisher")
        self.assertIn("Configured PR credential and retrying.", retry_event["detail"])
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["pr_publication_status"], "published")
        self.assertEqual(packet["summary"]["pr_publication_attempt_count"], 2)
        self.assertEqual(packet["summary"]["pr_publication_retry_request_count"], 1)
        self.assertFalse(packet["summary"]["pr_publication_retry_ready"])
        self.assertEqual(packet["summary"]["pr_publication_next_action_key"], "none")
        self.assertEqual(packet["summary"]["latest_pr_publication_retry_request"]["actor"], "publisher")

    def test_github_issue_event_redelivery_reuses_existing_task(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-demo",
                local_repository_path="fixtures/repos/demo_api",
                repository_ref="main",
            )
        )
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        first_task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-retry-1",
            signature=signature,
            secret="topsecret",
        )
        second_task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-retry-1",
            signature=signature,
            secret="topsecret",
        )

        self.assertEqual(first_task.id, second_task.id)
        self.assertEqual(len(service.list_tasks()), 1)
        delivery = service.get_delivery_record("delivery-retry-1")
        self.assertEqual(delivery.task_id, first_task.id)
        self.assertEqual(delivery.attempt_count, 2)
        self.assertEqual(delivery.conflict_count, 0)
        audit_events = service.audit_history(first_task.id)
        redelivery_event = next(event for event in audit_events if event["action"] == "task.webhook_redelivered")
        self.assertIn("attempt 2", redelivery_event["detail"])

    def test_github_issue_event_rejects_delivery_payload_conflict(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-demo",
                local_repository_path="fixtures/repos/demo_api",
            )
        )
        service.register_repository_source(
            RepositorySource(
                repository="acme/dependency-service",
                provider="github-demo",
                local_repository_path="fixtures/repos/dependency_service",
            )
        )

        sql_payload = Path("samples/github/issues/sql_injection_opened.json")
        dependency_payload = Path("samples/github/issues/dependency_upgrade_opened.json")
        sql_signature = self._build_signature(sql_payload.read_bytes(), "topsecret")
        dependency_signature = self._build_signature(dependency_payload.read_bytes(), "topsecret")

        original_task = service.create_task_from_github_issue_event_file(
            sql_payload,
            delivery_id="delivery-conflict-1",
            signature=sql_signature,
            secret="topsecret",
        )

        with self.assertRaises(ValueError):
            service.create_task_from_github_issue_event_file(
                dependency_payload,
                delivery_id="delivery-conflict-1",
                signature=dependency_signature,
                secret="topsecret",
            )

        delivery = service.get_delivery_record("delivery-conflict-1")
        self.assertEqual(delivery.conflict_count, 1)
        self.assertTrue(delivery.last_conflict_at)
        self.assertIn("repository 'acme/demo-api' != 'acme/dependency-service'", delivery.last_conflict_detail)
        audit_events = service.audit_history(original_task.id)
        conflict_event = next(event for event in audit_events if event["action"] == "task.webhook_delivery_conflict")
        self.assertIn("delivery-conflict-1", conflict_event["detail"])
        self.assertIn("issue 'GH-ISSUE-421' != 'GH-ISSUE-88'", conflict_event["detail"])

    def test_review_queue_summarizes_waiting_pr_ready_and_failed_tasks(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-demo",
                local_repository_path="fixtures/repos/demo_api",
                repository_ref="main",
            )
        )
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")
        waiting_task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-review-1",
            signature=signature,
            secret="topsecret",
        )

        pr_task = service.create_task_from_issue_file(Path("samples/issues/dependency_upgrade.json"))
        pr_task = service.approve_task(pr_task.id)
        pr_task = service.execute_task(pr_task.id)

        failed_issue = IssueRef(
            provider="github",
            repository="acme/missing-demo",
            external_id="GHSA-missing",
            title="Demo missing repository",
            description="This issue intentionally points at a missing repository source.",
            severity="high",
            repository_clone_url=str((run_root / "missing-repo").resolve()),
        )
        failed_task = service.create_from_issue(failed_issue)
        failed_task = service.approve_task(failed_task.id)
        failed_task = service.execute_task(failed_task.id)

        queue = service.list_review_queue()
        self.assertEqual(len(queue), 3)
        queue_by_id = {item["task_id"]: item for item in queue}

        waiting_item = queue_by_id[waiting_task.id]
        self.assertEqual(waiting_item["state"], TaskState.WAITING_FOR_APPROVAL.value)
        self.assertEqual(waiting_item["review_focus_key"], "approval")
        self.assertEqual(waiting_item["delivery_id"], "delivery-review-1")
        self.assertEqual(waiting_item["delivery_attempt_count"], 1)
        self.assertIn("awaiting_approval", waiting_item["attention_flags"])
        self.assertEqual(waiting_item["latest_audit_action"], "task.webhook_delivery_recorded")

        pr_item = queue_by_id[pr_task.id]
        self.assertEqual(pr_item["state"], TaskState.PR_READY.value)
        self.assertEqual(pr_item["review_focus_key"], "pr_review")
        self.assertEqual(pr_item["patch_strategy"], "dependency_version_upgrade")
        self.assertTrue(pr_item["has_pr_draft"])
        self.assertTrue(pr_item["has_prepared_commit"])
        self.assertIsNotNone(pr_item["prepared_commit_sha"])
        self.assertIn("pr_ready", pr_item["attention_flags"])
        self.assertIn("pr_draft_available", pr_item["attention_flags"])
        self.assertIn("commit_prepared", pr_item["attention_flags"])

        failed_item = queue_by_id[failed_task.id]
        self.assertEqual(failed_item["state"], TaskState.FAILED.value)
        self.assertEqual(failed_item["review_focus_key"], "failure_triage")
        self.assertIn("execution_failed", failed_item["attention_flags"])
        self.assertEqual(failed_item["latest_audit_action"], "task.failed")

    def test_review_packet_includes_curated_execution_and_delivery_context(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-demo",
                local_repository_path="fixtures/repos/demo_api",
                repository_ref="main",
            )
        )
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-packet-1",
            signature=signature,
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        packet = service.get_review_packet(task.id)

        self.assertEqual(packet["summary"]["task_id"], task.id)
        self.assertEqual(packet["summary"]["review_focus_key"], "pr_review")
        self.assertEqual(packet["task"]["state"], TaskState.PR_READY.value)
        self.assertEqual(packet["issue"]["repository"], "acme/demo-api")
        self.assertEqual(packet["delivery"]["delivery_id"], "delivery-packet-1")
        self.assertGreaterEqual(packet["audit_event_count"], 1)
        self.assertLessEqual(len(packet["recent_audit"]), 5)
        self.assertEqual(packet["execution"]["patch_strategy"], "sql_injection_parameterization")
        self.assertEqual(packet["execution"]["repository_provenance"]["provider"], "github-demo")
        self.assertEqual(packet["summary"]["prepared_commit_sha"], task.execution_result.prepared_commit.commit_sha)
        self.assertEqual(packet["pr_draft"]["branch_name"], task.pr_draft.branch_name)
        self.assertTrue(any("Review the proposed diff" in item for item in packet["review_checklist"]))
        self.assertTrue(any("Confirm repository provenance" in item for item in packet["review_checklist"]))
        self.assertTrue(any("prepared commit SHA" in item for item in packet["review_checklist"]))

    def test_approve_task_records_review_comment(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        task = service.approve_task(task.id, comment="Looks scoped and safe to run.")

        self.assertEqual(task.state, TaskState.APPROVED)
        approve_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.approved")
        self.assertIn("Looks scoped and safe to run.", approve_event["detail"])

    def test_reject_task_moves_to_rejected_and_surfaces_reason(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        task = service.reject_task(task.id, "Needs manual investigation before execution.")

        self.assertEqual(task.state, TaskState.REJECTED)
        queue = service.review_queue([TaskState.REJECTED.value])
        self.assertEqual([item["task_id"] for item in queue], [task.id])
        self.assertEqual(queue[0]["review_focus_key"], "rejected")
        self.assertTrue(queue[0]["needs_attention"])
        self.assertEqual(queue[0]["latest_review_decision"]["action"], "task.rejected")
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["latest_review_decision"]["action"], "task.rejected")
        self.assertIn("Needs manual investigation", packet["summary"]["review_focus"])

    def test_resubmit_task_returns_rejected_task_to_waiting_for_approval(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-demo",
                local_repository_path="fixtures/repos/demo_api",
            )
        )
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        signature = self._build_signature(payload_path.read_bytes(), "topsecret")

        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-resubmit-1",
            signature=signature,
            secret="topsecret",
        )
        task = service.reject_task(task.id, "Need a revised review pass before execution.")
        task = service.resubmit_task(task.id, comment="Plan updated and ready for another approval.")

        self.assertEqual(task.state, TaskState.WAITING_FOR_APPROVAL)
        self.assertEqual(task.issue.repository, "acme/demo-api")
        self.assertIsNotNone(task.repository_source)
        self.assertEqual(task.repository_source.provider, "github-demo")
        queue_item = next(item for item in service.review_queue() if item["task_id"] == task.id)
        self.assertEqual(queue_item["review_focus_key"], "approval")
        self.assertEqual(queue_item["latest_review_decision"]["action"], "task.resubmitted")
        self.assertIn("Plan updated and ready for another approval", queue_item["review_focus"])
        packet = service.review_packet(task.id)
        self.assertEqual(packet["summary"]["latest_review_decision"]["action"], "task.resubmitted")
        self.assertEqual(packet["delivery"]["delivery_id"], "delivery-resubmit-1")
        resubmit_event = next(event for event in service.audit_history(task.id) if event["action"] == "task.resubmitted")
        self.assertIn("Plan updated and ready for another approval", resubmit_event["detail"])

    def test_resubmit_task_requires_rejected_state(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))

        with self.assertRaises(ValueError):
            service.resubmit_task(task.id, comment="Trying to resubmit too early.")

    def test_acknowledge_delivery_conflict_records_triage_metadata(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-demo",
                local_repository_path="fixtures/repos/demo_api",
            )
        )
        service.register_repository_source(
            RepositorySource(
                repository="acme/dependency-service",
                provider="github-demo",
                local_repository_path="fixtures/repos/dependency_service",
            )
        )

        sql_payload = Path("samples/github/issues/sql_injection_opened.json")
        dependency_payload = Path("samples/github/issues/dependency_upgrade_opened.json")
        sql_signature = self._build_signature(sql_payload.read_bytes(), "topsecret")
        dependency_signature = self._build_signature(dependency_payload.read_bytes(), "topsecret")

        original_task = service.create_task_from_github_issue_event_file(
            sql_payload,
            delivery_id="delivery-conflict-ack-1",
            signature=sql_signature,
            secret="topsecret",
        )
        with self.assertRaises(ValueError):
            service.create_task_from_github_issue_event_file(
                dependency_payload,
                delivery_id="delivery-conflict-ack-1",
                signature=dependency_signature,
                secret="topsecret",
            )

        record = service.acknowledge_delivery_conflict(
            "delivery-conflict-ack-1",
            "Confirmed duplicate delivery from manual replay test.",
        )

        self.assertEqual(record.conflict_acknowledged_by, "operator")
        self.assertIn("manual replay test", record.conflict_acknowledgement_note)
        queue_item = next(item for item in service.review_queue() if item["task_id"] == original_task.id)
        self.assertFalse(queue_item["needs_attention"])
        self.assertIn("delivery_conflict_acknowledged", queue_item["attention_flags"])
        packet = service.review_packet(original_task.id)
        self.assertEqual(packet["delivery"]["conflict_acknowledged_by"], "operator")
        ack_event = next(
            event
            for event in service.audit_history(original_task.id)
            if event["action"] == "task.webhook_delivery_conflict_acknowledged"
        )
        self.assertIn("Confirmed duplicate delivery", ack_event["detail"])
    def test_execute_marks_task_failed_when_repository_source_is_missing(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        issue = IssueRef(
            provider="github",
            repository="acme/missing-demo",
            external_id="GHSA-missing",
            title="Demo missing repository",
            description="This issue intentionally points at a missing repository source.",
            severity="high",
            repository_clone_url=str((run_root / "missing-repo").resolve()),
        )

        task = service.create_from_issue(issue)
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        self.assertEqual(task.state, TaskState.FAILED)
        audit_events = service.audit_history(task.id)
        self.assertTrue(any(event["action"] == "task.failed" for event in audit_events))

    def _create_bare_remote_repo(self, destination: Path, source_fixture: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        seed_repo = destination.parent / f"{destination.stem}-seed"
        self._create_git_source_repo(seed_repo, source_fixture)
        completed = subprocess.run(
            ["git", "init", "--bare", "--initial-branch=main", str(destination.resolve())],
            cwd=destination.parent,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git error"
            self.fail(f"git bare init failed for test repo: {detail}")
        shutil.copytree(seed_repo / ".git" / "objects", destination / "objects", dirs_exist_ok=True)
        head_sha = self._git_output(seed_repo, ["rev-parse", "HEAD"])
        ref_path = destination / "refs" / "heads" / "main"
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_text(head_sha + "\n", encoding="utf-8")
        return destination

    def _create_git_source_repo(self, destination: Path, source_fixture: Path) -> Path:
        shutil.copytree(
            source_fixture,
            destination,
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache"),
        )
        self._run_git(destination, ["init", "-b", "main"])
        self._run_git(destination, ["config", "user.name", "FixFlow Test"])
        self._run_git(destination, ["config", "user.email", "fixflow-tests@example.local"])
        self._run_git(destination, ["add", "."])
        self._run_git(destination, ["commit", "-m", "Fixture baseline"])
        return destination

    def _run_git(self, repository_path: Path, args: list[str]) -> None:
        completed = subprocess.run(
            ["git", *args],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git error"
            self.fail(f"git command failed for test repo: {' '.join(args)}: {detail}")

    def _git_output(self, repository_path: Path, args: list[str]) -> str:
        completed = subprocess.run(
            ["git", *args],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git error"
            self.fail(f"git output command failed for test repo: {' '.join(args)}: {detail}")
        return completed.stdout.strip()

    def _git_bare_output(self, git_dir: Path, args: list[str]) -> str:
        completed = subprocess.run(
            ["git", f"--git-dir={git_dir.resolve()}", *args],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git error"
            self.fail(f"git bare output command failed for test repo: {' '.join(args)}: {detail}")
        return completed.stdout.strip()

    def _build_signature(self, raw_body: bytes, secret: str) -> str:
        return "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


if __name__ == "__main__":
    unittest.main()








