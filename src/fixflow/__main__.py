from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from fixflow.config import get_settings
from fixflow.domain.models import RepositorySource
from fixflow.services.task_service import (
    REVIEW_QUEUE_PUBLICATION_FAILURE_CATEGORIES,
    REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS,
    REVIEW_QUEUE_PUBLICATION_RUN_STATES,
    TaskService,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fixflow")
    parser.add_argument("--data-root", default=os.getenv("FIXFLOW_DATA_ROOT", ".fixflow"))
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo = subparsers.add_parser("demo", help="Run the full demo flow from an issue file.")
    demo.add_argument("issue_file")

    create = subparsers.add_parser("create", help="Create a task from an issue file.")
    create.add_argument("issue_file")

    ingest_github = subparsers.add_parser("ingest-github", help="Create a task from a GitHub issue event payload.")
    ingest_github.add_argument("event_file")
    ingest_github.add_argument("--event-name", default="issues")
    ingest_github.add_argument("--delivery-id")
    ingest_github.add_argument("--signature")

    approve = subparsers.add_parser("approve", help="Approve an existing task.")
    approve.add_argument("task_id")
    approve.add_argument("--comment")

    reject = subparsers.add_parser("reject", help="Reject a task that is waiting for approval.")
    reject.add_argument("task_id")
    reject.add_argument("--reason", required=True)

    resubmit = subparsers.add_parser("resubmit", help="Resubmit a rejected task back to the approval queue.")
    resubmit.add_argument("task_id")
    resubmit.add_argument("--note")

    execute = subparsers.add_parser("execute", help="Execute an approved task.")
    execute.add_argument("task_id")

    publish = subparsers.add_parser("publish", help="Publish a prepared task branch to its configured remote.")
    publish.add_argument("task_id")

    publish_check = subparsers.add_parser("publish-check", help="Inspect branch publication readiness for a PR-ready task.")
    publish_check.add_argument("task_id")

    publish_doctor = subparsers.add_parser("publish-doctor", help="Show branch publication remediation guidance for a task.")
    publish_doctor.add_argument("task_id")

    retry_publish = subparsers.add_parser("retry-publish", help="Retry a failed task branch publication and record the retry request.")
    retry_publish.add_argument("task_id")
    retry_publish.add_argument("--note")

    publish_pr = subparsers.add_parser("publish-pr", aliases=["create-pr"], help="Publish a PR from a published task branch.")
    publish_pr.add_argument("task_id")

    publish_pr_check = subparsers.add_parser("publish-pr-check", help="Inspect PR publication readiness for a PR-ready task.")
    publish_pr_check.add_argument("task_id")

    publish_pr_doctor = subparsers.add_parser("publish-pr-doctor", help="Show PR publication remediation guidance for a task.")
    publish_pr_doctor.add_argument("task_id")

    retry_publish_pr = subparsers.add_parser("retry-publish-pr", help="Retry a failed PR publication and record the retry request.")
    retry_publish_pr.add_argument("task_id")
    retry_publish_pr.add_argument("--note")

    complete = subparsers.add_parser("complete", help="Complete a PR-ready task.")
    complete.add_argument("task_id")

    show = subparsers.add_parser("show", help="Show a stored task.")
    show.add_argument("task_id")

    subparsers.add_parser("list", help="List stored tasks.")

    audit = subparsers.add_parser("audit", help="Show audit history for a task.")
    audit.add_argument("task_id")

    review_queue = subparsers.add_parser("review-queue", aliases=["review-list"], help="List reviewer/operator queue items.")
    review_queue.add_argument("--state", action="append", dest="states")
    review_queue.add_argument("--attention-flag", action="append", dest="attention_flags")
    review_queue.add_argument("--needs-attention", choices=["yes", "no"])
    review_queue.add_argument("--delivery-conflict-status", choices=["any", "pending", "acknowledged", "none"])
    review_queue.add_argument("--publication-status", choices=["any", "pending", "failed", "published", "none"])
    review_queue.add_argument("--pr-publication-status", choices=["any", "pending", "failed", "published", "none"])
    review_queue.add_argument("--publication-failure-category", choices=list(REVIEW_QUEUE_PUBLICATION_FAILURE_CATEGORIES))
    review_queue.add_argument("--pr-publication-failure-category", choices=list(REVIEW_QUEUE_PUBLICATION_FAILURE_CATEGORIES))
    review_queue.add_argument("--publication-next-action", choices=list(REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS))
    review_queue.add_argument("--pr-publication-next-action", choices=list(REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS))
    review_queue.add_argument("--publication-doctor-action", choices=list(REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS))
    review_queue.add_argument("--pr-publication-doctor-action", choices=list(REVIEW_QUEUE_PUBLICATION_NEXT_ACTIONS))
    review_queue.add_argument("--publication-run-state", choices=list(REVIEW_QUEUE_PUBLICATION_RUN_STATES))
    review_queue.add_argument("--pr-publication-run-state", choices=list(REVIEW_QUEUE_PUBLICATION_RUN_STATES))
    review_queue.add_argument("--replayed-only", action="store_true")
    review_queue.add_argument("--repository")
    review_queue.add_argument("--severity")

    review_show = subparsers.add_parser("review-show", help="Show a curated review packet for a task.")
    review_show.add_argument("task_id")

    repo_add = subparsers.add_parser("repo-add", help="Register or update a repository source.")
    repo_add.add_argument("repository")
    repo_add.add_argument("--provider", default="manual")
    repo_add.add_argument("--clone-url")
    repo_add.add_argument("--clone-url-template")
    repo_add.add_argument("--local-path")
    repo_add.add_argument("--ref")
    repo_add.add_argument("--clone-strategy", choices=["auto", "copy", "git_clone"], default="auto")
    repo_add.add_argument("--allow-network-clone", action="store_true")
    repo_add.add_argument("--credential-env")
    repo_add.add_argument("--require-credential", action="store_true")
    repo_add.add_argument("--allow-branch-push", action="store_true")
    repo_add.add_argument("--publish-credential-env")
    repo_add.add_argument("--require-publish-credential", action="store_true")
    repo_add.add_argument("--allow-pr-publication", action="store_true")
    repo_add.add_argument("--pr-publication-mode", choices=["record_only", "github_cli"], default="record_only")
    repo_add.add_argument("--pr-credential-env")
    repo_add.add_argument("--require-pr-credential", action="store_true")
    repo_add.add_argument("--pr-base-branch")
    repo_add.add_argument("--notes", default="")

    repo_show = subparsers.add_parser("repo-show", help="Show a registered repository source.")
    repo_show.add_argument("repository")

    subparsers.add_parser("repo-list", help="List registered repository sources.")

    delivery_show = subparsers.add_parser("delivery-show", help="Show a recorded GitHub delivery.")
    delivery_show.add_argument("delivery_id")

    delivery_ack = subparsers.add_parser("delivery-ack", help="Acknowledge a delivery conflict.")
    delivery_ack.add_argument("delivery_id")
    delivery_ack.add_argument("--note", required=True)

    subparsers.add_parser("delivery-list", help="List recorded GitHub deliveries.")
    return parser


def print_payload(payload) -> None:
    if isinstance(payload, list):
        serialized = [item.to_dict() if hasattr(item, "to_dict") else item for item in payload]
        print(json.dumps(serialized, indent=2, ensure_ascii=True))
        return
    if hasattr(payload, "to_dict"):
        print(json.dumps(payload.to_dict(), indent=2, ensure_ascii=True))
        return
    print(json.dumps(payload, indent=2, ensure_ascii=True))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    service = TaskService(Path(args.data_root))
    settings = get_settings()

    if args.command == "demo":
        print_payload(service.demo(args.issue_file))
        return 0
    if args.command == "create":
        print_payload(service.create_task_from_issue_file(args.issue_file))
        return 0
    if args.command == "ingest-github":
        print_payload(
            service.create_task_from_github_issue_event_file(
                args.event_file,
                event_name=args.event_name,
                delivery_id=args.delivery_id,
                signature=args.signature,
                secret=settings.github_webhook_secret,
            )
        )
        return 0
    if args.command == "approve":
        print_payload(service.approve_task(args.task_id, comment=args.comment))
        return 0
    if args.command == "reject":
        print_payload(service.reject_task(args.task_id, args.reason))
        return 0
    if args.command == "resubmit":
        print_payload(service.resubmit_task(args.task_id, comment=args.note))
        return 0
    if args.command == "execute":
        print_payload(service.execute_task(args.task_id))
        return 0
    if args.command == "publish":
        print_payload(service.publish_task(args.task_id).to_dict())
        return 0
    if args.command == "publish-check":
        print_payload(service.publication_preflight(args.task_id))
        return 0
    if args.command == "publish-doctor":
        print_payload(service.publication_doctor(args.task_id))
        return 0
    if args.command == "retry-publish":
        print_payload(service.retry_publish_task(args.task_id, note=args.note).to_dict())
        return 0
    if args.command in {"publish-pr", "create-pr"}:
        print_payload(service.publish_pull_request(args.task_id).to_dict())
        return 0
    if args.command == "publish-pr-check":
        print_payload(service.pr_publication_preflight(args.task_id))
        return 0
    if args.command == "publish-pr-doctor":
        print_payload(service.pr_publication_doctor(args.task_id))
        return 0
    if args.command == "retry-publish-pr":
        print_payload(service.retry_publish_pull_request(args.task_id, note=args.note).to_dict())
        return 0
    if args.command == "complete":
        print_payload(service.complete_task(args.task_id))
        return 0
    if args.command == "show":
        print_payload(service.show_task(args.task_id))
        return 0
    if args.command == "list":
        print_payload([task.to_dict() for task in service.list_tasks()])
        return 0
    if args.command == "audit":
        print_payload(service.audit_history(args.task_id))
        return 0
    if args.command in {"review-queue", "review-list"}:
        needs_attention = None
        if args.needs_attention is not None:
            needs_attention = "yes" if args.needs_attention == "yes" else "no"
        replayed_only = True if args.replayed_only else None
        print_payload(
            service.review_queue(
                args.states,
                attention_flags=args.attention_flags,
                needs_attention=needs_attention,
                delivery_conflict_status=args.delivery_conflict_status,
                publication_status=args.publication_status,
                pr_publication_status=args.pr_publication_status,
                publication_failure_category=args.publication_failure_category,
                pr_publication_failure_category=args.pr_publication_failure_category,
                publication_next_action=args.publication_next_action,
                pr_publication_next_action=args.pr_publication_next_action,
                publication_doctor_action=args.publication_doctor_action,
                pr_publication_doctor_action=args.pr_publication_doctor_action,
                publication_run_state=args.publication_run_state,
                pr_publication_run_state=args.pr_publication_run_state,
                replayed_only=replayed_only,
                repository=args.repository,
                severity=args.severity,
            )
        )
        return 0
    if args.command == "review-show":
        print_payload(service.review_packet(args.task_id))
        return 0
    if args.command == "repo-add":
        source = RepositorySource(
            repository=args.repository,
            provider=args.provider,
            repository_clone_url=args.clone_url,
            clone_url_template=args.clone_url_template,
            local_repository_path=args.local_path,
            repository_ref=args.ref,
            clone_strategy=args.clone_strategy,
            allow_network_clone=args.allow_network_clone,
            credential_env_var=args.credential_env,
            require_credential=args.require_credential,
            allow_branch_push=args.allow_branch_push,
            publish_credential_env_var=args.publish_credential_env,
            require_publish_credential=args.require_publish_credential,
            allow_pr_publication=args.allow_pr_publication,
            pr_publication_mode=args.pr_publication_mode,
            pr_credential_env_var=args.pr_credential_env,
            require_pr_credential=args.require_pr_credential,
            pr_base_branch=args.pr_base_branch,
            notes=args.notes,
        )
        print_payload(service.register_repository_source(source))
        return 0
    if args.command == "repo-show":
        print_payload(service.get_repository_source(args.repository))
        return 0
    if args.command == "repo-list":
        print_payload(service.list_repository_sources())
        return 0
    if args.command == "delivery-show":
        print_payload(service.get_delivery_record(args.delivery_id))
        return 0
    if args.command == "delivery-ack":
        print_payload(service.acknowledge_delivery_conflict(args.delivery_id, args.note))
        return 0
    if args.command == "delivery-list":
        print_payload(service.list_delivery_records())
        return 0

    parser.error(f"Unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())








