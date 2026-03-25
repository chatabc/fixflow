import unittest

from fixflow.domain.models import IssueRef, PatchTask, TaskState
from fixflow.domain.workflow import WorkflowError, transition


class WorkflowTests(unittest.TestCase):
    def test_valid_transition_path(self) -> None:
        task = PatchTask(
            issue=IssueRef(
                provider="github",
                repository="acme/demo-api",
                external_id="GHSA-1",
                title="Fix issue",
                description="Example",
                severity="high",
            )
        )

        transition(task, TaskState.PLANNED)
        transition(task, TaskState.WAITING_FOR_APPROVAL)
        transition(task, TaskState.APPROVED)

        self.assertEqual(task.state, TaskState.APPROVED)

    def test_waiting_for_approval_can_be_rejected(self) -> None:
        task = PatchTask(
            issue=IssueRef(
                provider="github",
                repository="acme/demo-api",
                external_id="GHSA-1",
                title="Fix issue",
                description="Example",
                severity="high",
            )
        )

        transition(task, TaskState.PLANNED)
        transition(task, TaskState.WAITING_FOR_APPROVAL)
        transition(task, TaskState.REJECTED)

        self.assertEqual(task.state, TaskState.REJECTED)

    def test_rejected_task_can_be_resubmitted_for_review(self) -> None:
        task = PatchTask(
            issue=IssueRef(
                provider="github",
                repository="acme/demo-api",
                external_id="GHSA-1",
                title="Fix issue",
                description="Example",
                severity="high",
            )
        )

        transition(task, TaskState.PLANNED)
        transition(task, TaskState.WAITING_FOR_APPROVAL)
        transition(task, TaskState.REJECTED)
        transition(task, TaskState.WAITING_FOR_APPROVAL)

        self.assertEqual(task.state, TaskState.WAITING_FOR_APPROVAL)

    def test_invalid_transition_raises(self) -> None:
        task = PatchTask(
            issue=IssueRef(
                provider="github",
                repository="acme/demo-api",
                external_id="GHSA-1",
                title="Fix issue",
                description="Example",
                severity="high",
            )
        )

        with self.assertRaises(WorkflowError):
            transition(task, TaskState.APPROVED)


if __name__ == "__main__":
    unittest.main()