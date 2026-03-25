# Architecture

## Design Principles

- keep the first release deterministic and inspectable
- make approval and audit mandatory
- separate planning, execution, and integration boundaries
- prefer local-first behavior before hosted infrastructure

## Core Components

### 1. Domain Model

Defines:

- issue references
- repair plan steps
- approval state
- execution results
- structured file edits
- per-task diff stats
- git workspace metadata
- repository source definitions, clone-policy hints, clone URL templates, credential-boundary hints, branch-publication policy hints, and PR-publication policy hints
- repository provenance captured at execution time
- transient GitHub webhook context
- persisted GitHub delivery records for retry-safe ingestion, conflict tracking, and operator acknowledgement metadata
- unified diffs
- PR draft metadata and PR publication results
- patch task lifecycle state

This lives in `src/fixflow/domain/`.

### 2. Planner

The current `RuleBasedPlanner` converts structured issue data into a minimal repair plan.

It currently has explicit branches for:

- SQL injection style fixes
- dependency upgrade style fixes
- a generic fallback path

This lives in `src/fixflow/runtime/planner.py`.

### 3. Workflow Engine

The workflow engine enforces valid task transitions:

`triage -> planned -> waiting_for_approval -> approved -> executing -> validated -> pr_ready -> completed`

It also supports:

- `waiting_for_approval -> rejected`
- `rejected -> waiting_for_approval`
- `failed` from any non-terminal state

`rejected` is a review-side holding state in the current MVP. Reviewers can resubmit the same task back into `waiting_for_approval` without losing the existing plan, repository source, or delivery linkage.

This lives in `src/fixflow/domain/workflow.py`.

### 4. Storage + Audit

- `JsonTaskStore` persists task snapshots and supports task listing
- `JsonRepositorySourceStore` persists repository-source registrations keyed by repository name
- `JsonGitHubDeliveryStore` persists delivery metadata keyed by GitHub delivery id
- `AuditLog` records append-only JSONL events and can replay event history

These live in `src/fixflow/runtime/`.

### 5. Workspace Manager

Each task gets its own local workspace directory under `.fixflow/workspaces/<task-id>/`.

This lives in `src/fixflow/runtime/workspace.py`.

### 6. Edit Primitives

`src/fixflow/runtime/editing.py` provides reusable text-edit helpers.

The current helpers can:

- replace exact text inside a repository-relative file
- replace a regex-style pattern inside a repository-relative file
- insert content before or after an anchor string
- delete an exact text block
- capture before/after content for each change
- generate a unified diff for each file edit
- compute per-edit line additions and removals
- aggregate task-level diff stats across all edits

### 7. Patch Strategy System

`src/fixflow/runtime/patcher.py` contains a small strategy registry instead of a single hard-coded patch path.

It includes:

- `PatchStrategy` as the behavior contract
- `SqlInjectionPatchStrategy`
- `DependencyVersionPatchStrategy`
- `DeterministicPatcher` as the first-match strategy selector

The patcher returns the selected strategy name and the structured edits it applied.

### 8. Repository Source Resolution

`TaskService` resolves repository sources before a task is persisted.

Resolution order is:

1. explicit source hints already present on the issue
2. a registered repository source matching `issue.repository`
3. failure later during execution if no source is available

The resolved source is persisted with the task so provider, ref, clone-policy metadata, rendered clone URLs, credential-boundary hints, branch-publication policy, and PR-publication policy survive a later approval/execution pass. Registered clone URL templates can derive a concrete clone URL from `{repository}`, `{repository_owner}`, and `{repository_name}` before execution.

### 9. GitHub Issue Adapter

`src/fixflow/integrations/github.py` handles three related paths:

- direct issue fixture files that already match `IssueRef`
- GitHub issue-event payloads mapped into `IssueRef`
- webhook-style issue ingestion with event validation and optional signature verification

The adapter can:

- validate the minimal supported webhook surface (`issues` with `opened` or `reopened`)
- verify `X-Hub-Signature-256` against raw request bytes when a secret is configured
- extract `sender.login`, `action`, and `delivery_id` into transient webhook context
- read `repository.full_name`
- map `issue.number`, `title`, `body`, and label names
- derive a severity from labels or known security markers
- render PR drafts that include repository provenance from execution output
- publish pull requests through provider-aware modes such as `record_only` and `github_cli`

### 10. Delivery Idempotency Layer

`TaskService` treats GitHub delivery ids as durable replay keys.

The current behavior is:

- persist a `GitHubDeliveryRecord` the first time a delivery creates a task
- return the existing task when the same delivery is replayed
- increment `attempt_count` and `last_seen_at` on every redelivery
- write `task.webhook_redelivered` audit events for repeated deliveries
- increment `conflict_count`, record `last_conflict_detail`, and write `task.webhook_delivery_conflict` when a delivery id is reused with mismatched event metadata
- allow operators to acknowledge recorded conflicts with note, actor, and timestamp metadata
- reject delivery-id reuse when the incoming payload does not match the recorded event metadata

This keeps webhook retries safe while giving operators enough state to inspect bad replays.

### 11. Reviewer / Operator Summary Layer

The reviewer surface is intentionally derived, not persisted.

`TaskService` combines:

- task snapshots from `JsonTaskStore`
- the latest delivery record linked to a task
- recent audit events from `AuditLog`
- execution and PR metadata already stored on the task

This produces:

- a review queue for `waiting_for_approval`, `failed`, `rejected`, and `pr_ready` tasks
- filterable queue projections by attention flag, `needs_attention`, conflict status, branch-publication status, PR-publication status, replay status, repository, and severity, including `failed` publication states derived from audit events
- a review packet for one task with summary, checklist, recent audit, latest reviewer decision, delivery, execution, branch-publication, and PR-publication context
- acknowledgement-aware delivery conflict summaries so operators can separate untriaged conflicts from reviewed ones
- failure-aware publication summaries so reviewers can distinguish publish retries from normal pending handoff work, including derived failure categories, structured preflight readiness/blockers, doctor-style remediation guidance, live environment probes such as target reachability and GitHub CLI access checks, next-action guidance, attempt counts, retry-ready signals, and explicit retry-request metadata

Keeping this layer derived means we do not add another stateful store just to support reviewer/operator reads.

### 12. Local Execution Engine

`LocalExecutionEngine` turns an approved task into a real local validation run:

- resolves a configured repository source from the issue payload
- applies repository-source clone policy (`auto`, `copy`, `git_clone`) before workspace preparation
- renders any configured clone URL template before attempting a provider-managed clone
- enforces the repository-source network clone boundary for registered remote sources
- blocks remote clone execution early when a required credential env var is not present
- either prepares a git-backed source workspace or copies a plain local fixture repository
- preserves or initializes local git metadata for the workspace copy
- creates a dedicated task branch before patching
- captures repository provenance including provider, source kind, source location, requested ref, preparation mode, clone strategy, network-clone policy, and credential-boundary status
- applies the first matching deterministic patch strategy to the repo copy
- aggregates the file-edit diffs into a combined unified diff
- computes task-level diff stats from the edit list
- captures `git status` and `git diff --stat` after patching
- runs the configured validation command with `subprocess`
- when validation succeeds, stages the repo changes and prepares a local FixFlow commit on the task branch
- can later publish that prepared branch to an allowed repository target under branch-push and publish-credential policy
- feeds a later provider-aware PR publication seam that can record or publish the PR against a configured base branch
- captures exit code, stdout, stderr, prepared repo path, branch name, changed files, edit records, diff stats, provenance, diff text, and prepared commit metadata
- lets the service move the task to `pr_ready` or `failed`

This lives in `src/fixflow/runtime/executor.py`.

### 13. Service Layer

`TaskService` coordinates:

- repository-source registration and lookup
- direct issue-file ingestion
- GitHub issue-event ingestion
- GitHub webhook-style ingestion with audit context
- delivery recording, retry deduplication, conflict surfacing, and conflict acknowledgement
- repository-source hydration for issues
- plan generation
- approvals with optional reviewer comments
- rejections with explicit reasons
- resubmissions with reviewer notes
- execution, branch-publication, and PR-publication state changes
- task-branch naming
- repository-prepared audit events
- prepared-commit audit events
- published-branch audit events
- published-PR audit events
- patch/audit events with diff summaries and provenance hints
- PR draft preparation and PR publication result persistence
- derived reviewer/operator projections such as review queues and curated task packets
- completion and audit/history reads

This lives in `src/fixflow/services/task_service.py`.

### 14. API Layer

`src/fixflow/api/app.py` exposes the service layer over HTTP when FastAPI is installed.

Current endpoints cover:

- health checks
- repository registration and listing
- delivery record inspection and acknowledgement
- reviewer queue and task-packet reads
- direct task creation
- dev/demo GitHub payload ingestion through `POST /ingest/github`
- webhook-style GitHub issue ingestion through `POST /webhooks/github/issues`
- task reads
- audit reads
- approval, rejection, resubmission, execution, branch-publication, PR-publication, and completion actions

The webhook endpoint is the place where raw request bytes and GitHub headers are available, so signature verification stays at the HTTP boundary instead of leaking into execution logic.

## Planned Near-Term Additions

- authenticated provider-managed remote cloning, branch push, and live PR publication on top of the new clone-policy abstraction
- live GitHub delivery wiring and GitHub App installation/auth around the new webhook seam
- model-backed planner and patch generator
- reviewer UI for approvals, rejections, queue browsing, and audit playback
- provider-backed live PR publication on top of the new verified `github_cli` seam











