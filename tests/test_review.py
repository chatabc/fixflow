import hashlib
import hmac
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fixflow.domain.models import IssueRef, PublicationResult, RepositorySource, TaskState
from fixflow.services.task_service import TaskService


class ReviewSurfaceTests(unittest.TestCase):
    def test_review_queue_includes_waiting_pr_ready_and_failed_tasks(self) -> None:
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

        waiting_task = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-review-queue",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )

        pr_ready_task = service.create_task_from_issue_file(Path("samples/issues/dependency_upgrade.json"))
        pr_ready_task = service.approve_task(pr_ready_task.id)
        pr_ready_task = service.execute_task(pr_ready_task.id)

        failed_task = service.create_from_issue(
            IssueRef(
                provider="github",
                repository="acme/missing-demo",
                external_id="GHSA-review-failed",
                title="Missing repository source for review queue",
                description="This task is used to exercise the failed review path.",
                severity="high",
                repository_clone_url=str((run_root / "missing-repo").resolve()),
            )
        )
        failed_task = service.approve_task(failed_task.id)
        failed_task = service.execute_task(failed_task.id)

        completed_task = service.demo(Path("samples/issues/sql_injection.json"))

        queue = service.review_queue()

        queued_ids = {item["task_id"] for item in queue}
        self.assertIn(waiting_task.id, queued_ids)
        self.assertIn(pr_ready_task.id, queued_ids)
        self.assertIn(failed_task.id, queued_ids)
        self.assertNotIn(completed_task.id, queued_ids)

        waiting_item = next(item for item in queue if item["task_id"] == waiting_task.id)
        self.assertEqual(waiting_item["state"], TaskState.WAITING_FOR_APPROVAL.value)
        self.assertEqual(waiting_item["latest_delivery"]["delivery_id"], "delivery-review-queue")
        self.assertEqual(waiting_item["latest_audit"]["action"], "task.webhook_delivery_recorded")
        self.assertIn("Awaiting approval", waiting_item["review_focus"])

        pr_ready_item = next(item for item in queue if item["task_id"] == pr_ready_task.id)
        self.assertEqual(pr_ready_item["state"], TaskState.PR_READY.value)
        self.assertEqual(pr_ready_item["latest_audit"]["action"], "task.pr_ready")
        self.assertIn("PR draft is ready for review", pr_ready_item["review_focus"])
        self.assertEqual(pr_ready_item["changed_files"], ["requirements.txt"])

        failed_item = next(item for item in queue if item["task_id"] == failed_task.id)
        self.assertEqual(failed_item["state"], TaskState.FAILED.value)
        self.assertTrue(failed_item["needs_attention"])
        self.assertEqual(failed_item["latest_audit"]["action"], "task.failed")
        self.assertIn("Execution failed", failed_item["review_focus"])

    def test_review_packet_summarizes_issue_plan_delivery_execution_and_pr(self) -> None:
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
        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-review-packet",
            signature=self._build_signature(payload_path.read_bytes(), "topsecret"),
            secret="topsecret",
        )
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)

        packet = service.review_packet(task.id)

        self.assertEqual(packet["task"]["id"], task.id)
        self.assertEqual(packet["task"]["state"], TaskState.PR_READY.value)
        self.assertFalse(packet["task"]["needs_attention"])
        self.assertEqual(packet["issue"]["external_id"], "GH-ISSUE-421")
        self.assertGreater(len(packet["plan"]), 0)
        self.assertEqual(packet["latest_delivery"]["delivery_id"], "delivery-review-packet")
        self.assertEqual(packet["audit_summary"]["latest_event"]["action"], "task.pr_ready")
        self.assertGreaterEqual(packet["audit_summary"]["event_count"], 1)
        self.assertEqual(packet["execution_result"]["patch_strategy"], "sql_injection_parameterization")
        self.assertEqual(packet["execution_result"]["repository_provenance"]["provider"], "github-demo")
        self.assertTrue(packet["pr_draft"]["branch_name"].startswith("fixflow/"))

    def test_review_queue_can_filter_pending_vs_acknowledged_delivery_conflicts(self) -> None:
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

        pending_task = service.create_task_from_github_issue_event_file(
            sql_payload,
            delivery_id="delivery-filter-pending",
            signature=sql_signature,
            secret="topsecret",
        )
        with self.assertRaises(ValueError):
            service.create_task_from_github_issue_event_file(
                dependency_payload,
                delivery_id="delivery-filter-pending",
                signature=dependency_signature,
                secret="topsecret",
            )

        acknowledged_task = service.create_task_from_github_issue_event_file(
            sql_payload,
            delivery_id="delivery-filter-acknowledged",
            signature=sql_signature,
            secret="topsecret",
        )
        with self.assertRaises(ValueError):
            service.create_task_from_github_issue_event_file(
                dependency_payload,
                delivery_id="delivery-filter-acknowledged",
                signature=dependency_signature,
                secret="topsecret",
            )
        service.acknowledge_delivery_conflict(
            "delivery-filter-acknowledged",
            "Reviewed duplicate delivery metadata.",
        )

        pending_queue = service.review_queue(delivery_conflict_status="pending")
        acknowledged_queue = service.review_queue(delivery_conflict_status="acknowledged")

        self.assertEqual([item["task_id"] for item in pending_queue], [pending_task.id])
        self.assertTrue(pending_queue[0]["needs_attention"])
        self.assertEqual(pending_queue[0]["delivery_conflict_status"], "pending")
        self.assertEqual([item["task_id"] for item in acknowledged_queue], [acknowledged_task.id])
        self.assertFalse(acknowledged_queue[0]["needs_attention"])
        self.assertEqual(acknowledged_queue[0]["delivery_conflict_status"], "acknowledged")
        self.assertIn("delivery_conflict_acknowledged", acknowledged_queue[0]["attention_flags"])
        packet = service.review_packet(acknowledged_task.id)
        self.assertEqual(packet["summary"]["delivery_conflict_status"], "acknowledged")

    def test_review_queue_can_apply_combined_operator_filters(self) -> None:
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
            delivery_id="delivery-filter-replayed",
            signature=signature,
            secret="topsecret",
        )
        task = service.create_task_from_github_issue_event_file(
            payload_path,
            delivery_id="delivery-filter-replayed",
            signature=signature,
            secret="topsecret",
        )

        queue = service.review_queue(
            states=[TaskState.WAITING_FOR_APPROVAL.value],
            attention_flags=["awaiting_approval", "delivery_replayed"],
            needs_attention=False,
            replayed_only=True,
            repository="acme/demo-api",
            severity="high",
        )

        self.assertEqual([item["task_id"] for item in queue], [task.id])
        self.assertTrue(queue[0]["delivery_replayed"])
        self.assertEqual(queue[0]["delivery_conflict_status"], "none")
        self.assertEqual(queue[0]["delivery_attempt_count"], 2)

    def test_review_queue_can_filter_by_branch_and_pr_publication_status(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        source_repo = self._create_git_source_repo(run_root / "source-repo", Path("fixtures/repos/demo_api"))

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=str(source_repo.resolve()),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_branch_push=True,
                allow_pr_publication=True,
                pr_publication_mode="record_only",
            )
        )

        pending_publication = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-publication-pending",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        pending_publication = service.approve_task(pending_publication.id)
        pending_publication = service.execute_task(pending_publication.id)

        published_branch = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-publication-published",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        published_branch = service.approve_task(published_branch.id)
        published_branch = service.execute_task(published_branch.id)
        published_branch = service.publish_task(published_branch.id)

        published_pr = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-pr-published",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        published_pr = service.approve_task(published_pr.id)
        published_pr = service.execute_task(published_pr.id)
        published_pr = service.publish_task(published_pr.id)
        published_pr = service.publish_pull_request(published_pr.id)

        publication_pending_queue = service.review_queue(publication_status="pending")
        publication_published_queue = service.review_queue(publication_status="published")
        publication_ready_queue = service.review_queue(publication_run_state="ready_now")
        publication_completed_queue = service.review_queue(publication_run_state="completed")
        pr_pending_queue = service.review_queue(pr_publication_status="pending")
        pr_published_queue = service.review_queue(pr_publication_status="published")
        pr_ready_queue = service.review_queue(pr_publication_run_state="ready_now")
        pr_completed_queue = service.review_queue(pr_publication_run_state="completed")

        self.assertIn(pending_publication.id, [item["task_id"] for item in publication_pending_queue])
        self.assertNotIn(published_branch.id, [item["task_id"] for item in publication_pending_queue])
        self.assertIn(published_branch.id, [item["task_id"] for item in publication_published_queue])
        self.assertIn(published_pr.id, [item["task_id"] for item in publication_published_queue])
        self.assertIn(published_branch.id, [item["task_id"] for item in pr_pending_queue])
        self.assertNotIn(published_pr.id, [item["task_id"] for item in pr_pending_queue])
        self.assertIn(pending_publication.id, [item["task_id"] for item in publication_ready_queue])
        self.assertEqual(publication_ready_queue[0]["publication_run_state_key"], "ready_now")
        self.assertIn(published_branch.id, [item["task_id"] for item in publication_completed_queue])
        self.assertIn(published_pr.id, [item["task_id"] for item in publication_completed_queue])
        self.assertIn(published_branch.id, [item["task_id"] for item in pr_ready_queue])
        self.assertEqual(pr_ready_queue[0]["pr_publication_run_state_key"], "ready_now")
        self.assertEqual([item["task_id"] for item in pr_completed_queue], [published_pr.id])
        self.assertEqual([item["task_id"] for item in pr_published_queue], [published_pr.id])
        self.assertEqual(pr_published_queue[0]["pr_publication_status"], "published")
        self.assertEqual(pr_published_queue[0]["publication_status"], "published")

    def test_review_queue_can_filter_by_publication_failure_category_and_next_action(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)
        source_repo = self._create_git_source_repo(run_root / "source-repo", Path("fixtures/repos/demo_api"))

        service = TaskService(run_root)
        service.register_repository_source(
            RepositorySource(
                repository="acme/demo-api",
                provider="github-managed",
                repository_clone_url=str(source_repo.resolve()),
                repository_ref="main",
                clone_strategy="git_clone",
                allow_branch_push=True,
                allow_pr_publication=True,
                pr_publication_mode="record_only",
            )
        )

        pending_publication = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-publication-next-action-pending",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        pending_publication = service.approve_task(pending_publication.id)
        pending_publication = service.execute_task(pending_publication.id)

        branch_target_failed = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-publication-next-action-failed",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        branch_target_failed = service.approve_task(branch_target_failed.id)
        branch_target_failed = service.execute_task(branch_target_failed.id)
        service.audit.record(branch_target_failed, "system", "task.publish_failed", "Publication target path does not exist.")

        pr_pending = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-pr-next-action-pending",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        pr_pending = service.approve_task(pr_pending.id)
        pr_pending = service.execute_task(pr_pending.id)
        pr_pending = service.publish_task(pr_pending.id)

        pr_failed = service.create_task_from_github_issue_event_file(
            Path("samples/github/issues/sql_injection_opened.json"),
            delivery_id="delivery-pr-next-action-failed",
            signature=self._build_signature(
                Path("samples/github/issues/sql_injection_opened.json").read_bytes(),
                "topsecret",
            ),
            secret="topsecret",
        )
        pr_failed = service.approve_task(pr_failed.id)
        pr_failed = service.execute_task(pr_failed.id)
        pr_failed = service.publish_task(pr_failed.id)
        service.audit.record(pr_failed, "system", "task.pr_publish_failed", "GitHub CLI returned exit code 1.")

        publication_pending_queue = service.review_queue(publication_next_action="publish_branch")
        publication_failure_queue = service.review_queue(publication_failure_category="target_missing")
        pr_pending_queue = service.review_queue(pr_publication_next_action="publish_pull_request")
        pr_failure_queue = service.review_queue(pr_publication_failure_category="provider_error")

        self.assertIn(pending_publication.id, [item["task_id"] for item in publication_pending_queue])
        self.assertTrue(all(item["publication_next_action_key"] == "publish_branch" for item in publication_pending_queue))
        self.assertEqual([item["task_id"] for item in publication_failure_queue], [branch_target_failed.id])
        self.assertEqual(publication_failure_queue[0]["publication_failure_category"], "target_missing")
        self.assertEqual(publication_failure_queue[0]["publication_next_action_key"], "publish_branch")
        self.assertIn(pr_pending.id, [item["task_id"] for item in pr_pending_queue])
        self.assertEqual(pr_pending_queue[0]["pr_publication_next_action_key"], "publish_pull_request")
        self.assertEqual([item["task_id"] for item in pr_failure_queue], [pr_failed.id])
        self.assertEqual(pr_failure_queue[0]["pr_publication_failure_category"], "provider_error")
        self.assertEqual(pr_failure_queue[0]["pr_publication_next_action_key"], "publish_pull_request")

        branch_packet = service.review_packet(branch_target_failed.id)
        self.assertEqual(branch_packet["summary"]["publication_failure_category"], "target_missing")
        self.assertEqual(branch_packet["summary"]["publication_next_action_key"], "publish_branch")
        self.assertIn("Publish the prepared branch", branch_packet["summary"]["publication_next_action"])
        self.assertIn("Next action:", branch_packet["summary"]["review_focus"])

        pr_packet = service.review_packet(pr_failed.id)
        self.assertEqual(pr_packet["summary"]["pr_publication_failure_category"], "provider_error")
        self.assertEqual(pr_packet["summary"]["pr_publication_next_action_key"], "publish_pull_request")
        self.assertIn("Publish the prepared pull request", pr_packet["summary"]["pr_publication_next_action"])


    def test_review_queue_can_filter_by_doctor_action(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)

        branch_task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        branch_task.repository_source = RepositorySource(
            repository="acme/demo-api",
            provider="github-managed",
            repository_clone_url="https://example.invalid/acme/demo-api.git",
            repository_ref="main",
            allow_branch_push=True,
        )
        service.store.save(branch_task)
        branch_task = service.approve_task(branch_task.id)
        branch_task = service.execute_task(branch_task.id)

        original_run = subprocess.run

        def fake_run(command, **kwargs):
            if command[:3] == ["git", "ls-remote", "--heads"]:
                return subprocess.CompletedProcess(command, 128, stdout="", stderr="Could not resolve host: example.invalid")
            return original_run(command, **kwargs)

        with patch("fixflow.services.task_service.subprocess.run", side_effect=fake_run):
            branch_queue = service.review_queue(publication_doctor_action="verify_remote_publication_target")

        self.assertEqual([item["task_id"] for item in branch_queue], [branch_task.id])
        self.assertEqual(branch_queue[0]["publication_doctor_action_key"], "verify_remote_publication_target")

    def test_review_queue_can_filter_failed_branch_and_pr_publication(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)

        publish_failed = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        publish_failed = service.approve_task(publish_failed.id)
        publish_failed = service.execute_task(publish_failed.id)
        service.audit.record(publish_failed, "system", "task.publish_failed", "Missing branch publication credential.")

        pr_failed = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        pr_failed = service.approve_task(pr_failed.id)
        pr_failed = service.execute_task(pr_failed.id)
        pr_failed.publication_result = PublicationResult(
            provider="github-demo",
            remote_url="record://acme/demo-api/fixflow",
            remote_branch=pr_failed.execution_result.prepared_branch_name,
            published_commit_sha=pr_failed.execution_result.prepared_commit.commit_sha,
        )
        pr_failed.touch()
        service.store.save(pr_failed)
        service.audit.record(pr_failed, "system", "task.pr_publish_failed", "GitHub CLI returned exit code 1.")

        publication_failed_queue = service.review_queue(publication_status="failed")
        pr_publication_failed_queue = service.review_queue(pr_publication_status="failed")

        self.assertEqual([item["task_id"] for item in publication_failed_queue], [publish_failed.id])
        self.assertEqual(publication_failed_queue[0]["publication_status"], "failed")
        self.assertEqual(publication_failed_queue[0]["publication_attempt_count"], 1)
        self.assertEqual(publication_failed_queue[0]["publication_failure_category"], "credential_missing")
        self.assertTrue(publication_failed_queue[0]["publication_retry_ready"])
        self.assertIn("publication_failed", publication_failed_queue[0]["attention_flags"])
        self.assertTrue(publication_failed_queue[0]["needs_attention"])

        self.assertEqual([item["task_id"] for item in pr_publication_failed_queue], [pr_failed.id])
        self.assertEqual(pr_publication_failed_queue[0]["pr_publication_status"], "failed")
        self.assertEqual(pr_publication_failed_queue[0]["pr_publication_attempt_count"], 1)
        self.assertEqual(pr_publication_failed_queue[0]["pr_publication_failure_category"], "provider_error")
        self.assertTrue(pr_publication_failed_queue[0]["pr_publication_retry_ready"])
        self.assertIn("pr_publication_failed", pr_publication_failed_queue[0]["attention_flags"])
        self.assertTrue(pr_publication_failed_queue[0]["needs_attention"])
        packet = service.review_packet(pr_failed.id)
        self.assertEqual(packet["summary"]["pr_publication_status"], "failed")
        self.assertEqual(packet["summary"]["pr_publication_failure_category"], "provider_error")
        self.assertEqual(packet["summary"]["latest_pr_publication_failure"]["detail"], "GitHub CLI returned exit code 1.")

    def test_review_packet_keeps_publication_retry_history_after_successful_retry(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        task = service.approve_task(task.id)
        task = service.execute_task(task.id)
        service.audit.record(task, "system", "task.publish_failed", "Missing required publication credential env var ''FIXFLOW_PUSH_TOKEN''.")
        task.publication_result = PublicationResult(
            provider="github-demo",
            remote_url="record://acme/demo-api/fixflow",
            remote_branch=task.execution_result.prepared_branch_name,
            published_commit_sha=task.execution_result.prepared_commit.commit_sha,
        )
        task.touch()
        service.store.save(task)
        service.audit.record(task, "system", "task.published", "Published branch after retry.")

        packet = service.review_packet(task.id)

        self.assertEqual(packet["summary"]["publication_status"], "published")
        self.assertEqual(packet["summary"]["publication_attempt_count"], 2)
        self.assertEqual(packet["summary"]["publication_failure_count"], 1)
        self.assertEqual(packet["summary"]["publication_failure_category"], "credential_missing")
        self.assertFalse(packet["summary"]["publication_retry_ready"])
        self.assertEqual(packet["publication_attempts"]["success_count"], 1)
        self.assertEqual(packet["publication_attempts"]["failure_count"], 1)

    def _build_signature(self, raw_body: bytes, secret: str) -> str:
        return "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

    def _create_git_source_repo(self, destination: Path, source_fixture: Path) -> Path:
        fixture_root = source_fixture.resolve()
        destination.mkdir(parents=True, exist_ok=True)
        for entry in fixture_root.iterdir():
            target = destination / entry.name
            if entry.is_dir():
                import shutil
                shutil.copytree(entry, target)
            else:
                target.write_bytes(entry.read_bytes())
        self._run_git(destination, ["init", "-b", "main"])
        self._run_git(destination, ["config", "user.name", "FixFlow Review Tests"])
        self._run_git(destination, ["config", "user.email", "review-tests@example.com"])
        self._run_git(destination, ["add", "."])
        self._run_git(destination, ["commit", "-m", "Initial fixture import"])
        return destination

    def _run_git(self, repository_path: Path, args: list[str]) -> None:
        import subprocess
        completed = subprocess.run(
            ["git", *args],
            cwd=repository_path,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown git error"
            raise AssertionError(f"git {' '.join(args)} failed: {detail}")


if __name__ == "__main__":
    unittest.main()











