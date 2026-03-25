from __future__ import annotations

import json
from pathlib import Path

from fixflow.config import get_settings
from fixflow.domain.models import IssueRef, RepositorySource
from fixflow.services.task_service import TaskService


def create_app(data_root: Path | None = None):
    try:
        from fastapi import FastAPI, HTTPException, Request
    except ImportError as exc:
        raise RuntimeError(
            "FastAPI is not installed. Install project dependencies before starting the FixFlow API."
        ) from exc

    settings = get_settings()
    service = TaskService(data_root or settings.data_root)
    app = FastAPI(title="FixFlow API")
    app.state.task_service = service

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/repositories")
    def list_repositories() -> list[dict]:
        return [source.to_dict() for source in app.state.task_service.list_repository_sources()]

    @app.post("/repositories", status_code=201)
    def register_repository(payload: dict) -> dict:
        try:
            source = RepositorySource(**payload)
            return app.state.task_service.register_repository_source(source).to_dict()
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/repositories/{repository_name:path}")
    def get_repository(repository_name: str) -> dict:
        try:
            return app.state.task_service.get_repository_source(repository_name).to_dict()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Repository source not found") from exc

    @app.get("/deliveries")
    def list_deliveries() -> list[dict]:
        return [record.to_dict() for record in app.state.task_service.list_delivery_records()]

    @app.get("/deliveries/{delivery_id}")
    def get_delivery(delivery_id: str) -> dict:
        try:
            return app.state.task_service.get_delivery_record(delivery_id).to_dict()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Delivery record not found") from exc

    @app.post("/deliveries/{delivery_id}/acknowledge")
    def acknowledge_delivery(delivery_id: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        try:
            note = payload.get("note", "")
            actor = payload.get("actor", "operator")
            return app.state.task_service.acknowledge_delivery_conflict(delivery_id, note=note, actor=actor).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/review/queue")
    def review_queue(
        state: list[str] | None = None,
        attention_flag: list[str] | None = None,
        needs_attention: bool | None = None,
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
        replayed_only: bool | None = None,
        repository: str | None = None,
        severity: str | None = None,
    ) -> list[dict]:
        try:
            return app.state.task_service.review_queue(
                state,
                attention_flags=attention_flag,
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
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/review/tasks/{task_id}")
    def get_review_packet(task_id: str) -> dict:
        try:
            return app.state.task_service.review_packet(task_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc

    @app.get("/tasks")
    def list_tasks() -> list[dict]:
        return [task.to_dict() for task in app.state.task_service.list_tasks()]

    @app.post("/tasks", status_code=201)
    def create_task(payload: dict) -> dict:
        try:
            issue = IssueRef(**payload)
            task = app.state.task_service.create_from_issue(issue)
            return task.to_dict()
        except TypeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/ingest/github", status_code=201)
    def ingest_github_issue_event(payload: dict) -> dict:
        try:
            task = app.state.task_service.create_task_from_github_issue_event(payload)
            return task.to_dict()
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/webhooks/github/issues", status_code=201)
    async def ingest_github_issue_webhook(request: Request) -> dict:
        raw_body = await request.body()
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Webhook body must be valid JSON.") from exc

        event_name = request.headers.get("X-GitHub-Event", "issues")
        delivery_id = request.headers.get("X-GitHub-Delivery")
        signature = request.headers.get("X-Hub-Signature-256")
        if settings.github_webhook_secret and not signature:
            raise HTTPException(
                status_code=400,
                detail="Missing X-Hub-Signature-256 header for configured GitHub webhook secret.",
            )

        try:
            task = app.state.task_service.create_task_from_github_issue_event(
                payload,
                event_name=event_name,
                delivery_id=delivery_id,
                signature=signature,
                secret=settings.github_webhook_secret,
                raw_body=raw_body,
            )
            return task.to_dict()
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/tasks/{task_id}/publish-check")
    def get_publication_preflight(task_id: str) -> dict:
        try:
            return app.state.task_service.publication_preflight(task_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc

    @app.get("/tasks/{task_id}/publish-doctor")
    def get_publication_doctor(task_id: str) -> dict:
        try:
            return app.state.task_service.publication_doctor(task_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc

    @app.get("/tasks/{task_id}/publish-pr-check")
    def get_pr_publication_preflight(task_id: str) -> dict:
        try:
            return app.state.task_service.pr_publication_preflight(task_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc

    @app.get("/tasks/{task_id}/publish-pr-doctor")
    def get_pr_publication_doctor(task_id: str) -> dict:
        try:
            return app.state.task_service.pr_publication_doctor(task_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc

    @app.get("/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        try:
            return app.state.task_service.get_task(task_id).to_dict()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc

    @app.get("/tasks/{task_id}/audit")
    def get_audit(task_id: str) -> list[dict]:
        return app.state.task_service.audit_history(task_id)

    @app.post("/tasks/{task_id}/approve")
    def approve_task(task_id: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        try:
            actor = payload.get("actor", "reviewer")
            comment = payload.get("comment")
            return app.state.task_service.approve_task(task_id, actor=actor, comment=comment).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/reject")
    def reject_task(task_id: str, payload: dict) -> dict:
        try:
            actor = payload.get("actor", "reviewer")
            reason = payload.get("reason", "")
            return app.state.task_service.reject_task(task_id, reason=reason, actor=actor).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/resubmit")
    def resubmit_task(task_id: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        try:
            actor = payload.get("actor", "reviewer")
            comment = payload.get("note")
            if comment is None:
                comment = payload.get("comment")
            return app.state.task_service.resubmit_task(task_id, actor=actor, comment=comment).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/execute")
    def execute_task(task_id: str) -> dict:
        try:
            return app.state.task_service.execute_task(task_id).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/publish")
    def publish_task(task_id: str) -> dict:
        try:
            return app.state.task_service.publish_task(task_id).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/retry-publish")
    def retry_publish_task(task_id: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        try:
            actor = payload.get("actor", "publisher")
            note = payload.get("note")
            return app.state.task_service.retry_publish_task(task_id, actor=actor, note=note).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/publish-pr")
    def publish_pull_request(task_id: str) -> dict:
        try:
            return app.state.task_service.publish_pull_request(task_id).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/retry-publish-pr")
    def retry_publish_pull_request(task_id: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        try:
            actor = payload.get("actor", "publisher")
            note = payload.get("note")
            return app.state.task_service.retry_publish_pull_request(task_id, actor=actor, note=note).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/complete")
    def complete_task(task_id: str) -> dict:
        try:
            return app.state.task_service.complete_task(task_id).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app


def main() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            "uvicorn is not installed. Install project dependencies before starting the FixFlow API."
        ) from exc

    settings = get_settings()
    uvicorn.run(create_app(settings.data_root), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()






