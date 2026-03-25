import unittest
from pathlib import Path
from uuid import uuid4

from fixflow.domain.models import TaskState
from fixflow.services.task_service import TaskService


class ReviewSurfaceUnitTests(unittest.TestCase):
    def test_review_queue_can_filter_by_state(self) -> None:
        run_root = Path(".tmp-tests") / uuid4().hex
        run_root.mkdir(parents=True, exist_ok=True)

        service = TaskService(run_root)
        waiting_task = service.create_task_from_issue_file(Path("samples/issues/sql_injection.json"))
        completed_task = service.demo(Path("samples/issues/dependency_upgrade.json"))

        queue = service.review_queue([TaskState.WAITING_FOR_APPROVAL.value])

        self.assertEqual([item["task_id"] for item in queue], [waiting_task.id])
        self.assertNotIn(completed_task.id, [item["task_id"] for item in queue])

    def test_review_queue_rejects_unknown_state_filter(self) -> None:
        service = TaskService(Path(".tmp-tests") / uuid4().hex)

        with self.assertRaises(ValueError):
            service.review_queue(["not-a-real-state"])

    def test_review_queue_rejects_unknown_attention_flag_filter(self) -> None:
        service = TaskService(Path(".tmp-tests") / uuid4().hex)

        with self.assertRaises(ValueError):
            service.review_queue(attention_flags=["not-a-real-flag"])

    def test_review_queue_rejects_unknown_delivery_conflict_status_filter(self) -> None:
        service = TaskService(Path(".tmp-tests") / uuid4().hex)

        with self.assertRaises(ValueError):
            service.review_queue(delivery_conflict_status="mystery")

    def test_review_queue_rejects_unknown_publication_status_filter(self) -> None:
        service = TaskService(Path(".tmp-tests") / uuid4().hex)

        with self.assertRaises(ValueError):
            service.review_queue(publication_status="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(pr_publication_status="mystery")

    def test_review_queue_rejects_unknown_publication_failure_category_and_next_action_filter(self) -> None:
        service = TaskService(Path(".tmp-tests") / uuid4().hex)

        with self.assertRaises(ValueError):
            service.review_queue(publication_failure_category="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(pr_publication_failure_category="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(publication_next_action="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(pr_publication_next_action="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(publication_doctor_action="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(pr_publication_doctor_action="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(publication_run_state="mystery")

        with self.assertRaises(ValueError):
            service.review_queue(pr_publication_run_state="mystery")

    def test_review_queue_rejects_unknown_boolean_filter_value(self) -> None:
        service = TaskService(Path(".tmp-tests") / uuid4().hex)

        with self.assertRaises(ValueError):
            service.review_queue(needs_attention="maybe")


if __name__ == "__main__":
    unittest.main()


