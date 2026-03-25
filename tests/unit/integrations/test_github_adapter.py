import hashlib
import hmac
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from fixflow.domain.models import IssueRef, PatchTask, PlanStep, PublicationResult, PullRequestDraft, RepositorySource
from fixflow.integrations.github import GitHubIssueAdapter


class GitHubIssueAdapterTests(unittest.TestCase):
    def test_load_issue_event_maps_github_payload_to_issue_ref(self) -> None:
        adapter = GitHubIssueAdapter()

        issue = adapter.load_issue_event(Path("samples/github/issues/sql_injection_opened.json"))

        self.assertEqual(issue.provider, "github")
        self.assertEqual(issue.repository, "acme/demo-api")
        self.assertEqual(issue.external_id, "GH-ISSUE-421")
        self.assertEqual(issue.severity, "high")
        self.assertIn("sql-injection", issue.labels)
        self.assertIn("username", issue.description)

    def test_load_issue_webhook_returns_context_and_verifies_signature(self) -> None:
        adapter = GitHubIssueAdapter()
        payload_path = Path("samples/github/issues/sql_injection_opened.json")
        raw_body = payload_path.read_bytes()
        secret = "topsecret"
        signature = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

        issue, webhook = adapter.load_issue_webhook(
            payload_path,
            event_name="issues",
            delivery_id="delivery-123",
            signature=signature,
            secret=secret,
        )

        self.assertEqual(issue.external_id, "GH-ISSUE-421")
        self.assertEqual(webhook.event_name, "issues")
        self.assertEqual(webhook.action, "opened")
        self.assertEqual(webhook.delivery_id, "delivery-123")
        self.assertEqual(webhook.sender_login, "security-bot")
        self.assertTrue(webhook.signature_verified)

    def test_issue_webhook_rejects_unsupported_event_name(self) -> None:
        adapter = GitHubIssueAdapter()
        payload = {
            "action": "opened",
            "repository": {"full_name": "acme/demo-api"},
            "issue": {"number": 1, "title": "Demo", "labels": []},
        }

        with self.assertRaises(ValueError):
            adapter.issue_from_webhook_payload(payload, event_name="pull_request")

    def test_issue_webhook_rejects_unsupported_action(self) -> None:
        adapter = GitHubIssueAdapter()
        payload = {
            "action": "closed",
            "repository": {"full_name": "acme/demo-api"},
            "issue": {"number": 1, "title": "Demo", "labels": []},
        }

        with self.assertRaises(ValueError):
            adapter.issue_from_webhook_payload(payload)

    def test_load_issue_event_rejects_payload_missing_required_fields(self) -> None:
        adapter = GitHubIssueAdapter()

        with self.assertRaises(ValueError):
            adapter.issue_from_event_payload({"repository": {}, "issue": {}})

    def test_publish_pull_request_github_cli_bridges_configured_credential_env_and_parses_url(self) -> None:
        adapter = GitHubIssueAdapter()
        task = self._build_task()
        source = RepositorySource(
            repository="acme/demo-api",
            provider="github-managed",
            allow_pr_publication=True,
            pr_publication_mode="github_cli",
            pr_credential_env_var="FIXFLOW_PR_TOKEN",
            require_pr_credential=True,
            pr_base_branch="main",
        )
        original_fixflow_token = os.environ.get("FIXFLOW_PR_TOKEN")
        original_gh_token = os.environ.pop("GH_TOKEN", None)
        os.environ["FIXFLOW_PR_TOKEN"] = "secret-token"
        observed: dict[str, object] = {}

        def fake_run(command, **kwargs):
            observed["command"] = command
            observed["env"] = kwargs.get("env")
            body_file = Path(command[-1])
            observed["body"] = body_file.read_text(encoding="utf-8")
            return subprocess.CompletedProcess(
                command,
                0,
                stdout="https://github.com/acme/demo-api/pull/42\n",
                stderr="",
            )

        try:
            with patch("fixflow.integrations.github.shutil.which", return_value="gh"):
                with patch("fixflow.integrations.github.subprocess.run", side_effect=fake_run):
                    result = adapter.publish_pull_request(task, source)
        finally:
            if original_fixflow_token is None:
                os.environ.pop("FIXFLOW_PR_TOKEN", None)
            else:
                os.environ["FIXFLOW_PR_TOKEN"] = original_fixflow_token
            if original_gh_token is not None:
                os.environ["GH_TOKEN"] = original_gh_token

        self.assertEqual(result.publication_mode, "github_cli")
        self.assertEqual(result.external_id, "42")
        self.assertEqual(result.url, "https://github.com/acme/demo-api/pull/42")
        self.assertEqual(result.base_branch, "main")
        self.assertEqual(result.head_branch, task.publication_result.remote_branch)
        self.assertEqual(result.credential_env_var, "FIXFLOW_PR_TOKEN")
        self.assertTrue(result.credential_required)
        self.assertTrue(result.credential_present)
        self.assertEqual(observed["command"][:5], ["gh", "pr", "create", "--repo", "acme/demo-api"])
        self.assertIn("Issue: GH-ISSUE-421", observed["body"])
        self.assertEqual(observed["env"]["GH_TOKEN"], "secret-token")

    def test_publish_pull_request_github_cli_rejects_missing_cli_binary(self) -> None:
        adapter = GitHubIssueAdapter()
        task = self._build_task()
        source = RepositorySource(
            repository="acme/demo-api",
            provider="github-managed",
            allow_pr_publication=True,
            pr_publication_mode="github_cli",
        )

        with patch("fixflow.integrations.github.shutil.which", return_value=None):
            with self.assertRaises(ValueError):
                adapter.publish_pull_request(task, source)

    def test_publish_pull_request_github_cli_rejects_missing_pr_url(self) -> None:
        adapter = GitHubIssueAdapter()
        task = self._build_task()
        source = RepositorySource(
            repository="acme/demo-api",
            provider="github-managed",
            allow_pr_publication=True,
            pr_publication_mode="github_cli",
        )

        with patch("fixflow.integrations.github.shutil.which", return_value="gh"):
            with patch(
                "fixflow.integrations.github.subprocess.run",
                return_value=subprocess.CompletedProcess(["gh"], 0, stdout="created\n", stderr=""),
            ):
                with self.assertRaises(ValueError):
                    adapter.publish_pull_request(task, source)

    def _build_task(self) -> PatchTask:
        task = PatchTask(
            issue=IssueRef(
                provider="github",
                repository="acme/demo-api",
                external_id="GH-ISSUE-421",
                title="SQL injection found in demo API",
                description="Use parameterized queries.",
                severity="high",
            ),
            plan=[PlanStep(key="plan", title="Prepare fix", detail="Review query and publish a fix.")],
        )
        task.pr_draft = PullRequestDraft(
            title="Fix GH-ISSUE-421: SQL injection found in demo API",
            body="Issue: GH-ISSUE-421\n\nProposed branch: fixflow/demo",
            branch_name="fixflow/demo",
        )
        task.publication_result = PublicationResult(
            provider="github-managed",
            remote_url="https://example.com/acme/demo-api.git",
            remote_branch="fixflow/demo",
            published_commit_sha="abc123def456abc123def456abc123def456abcd",
        )
        return task


if __name__ == "__main__":
    unittest.main()
