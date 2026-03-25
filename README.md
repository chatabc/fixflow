# FixFlow

FixFlow is a narrow MVP for a code-governance and security-fix agent. It focuses on one practical loop:

`issue or finding -> fix plan -> approval -> local execution -> validation -> prepared commit -> branch publish -> PR publication -> handoff`

This repository starts from the research in [`reports/`](reports/) and now includes a working Python skeleton with:

- a domain model for patch tasks, findings, repository sources, webhook context, repository provenance, and GitHub delivery records
- a deterministic workflow state machine
- local JSON task storage, repository-source storage, delivery storage, and append-only audit logs
- a rule-based planner for demo issues and ingested GitHub issue events
- a CLI that runs the end-to-end demo flow, manages repository registrations, inspects delivery records, surfaces reviewer packets, supports review actions, and ingests GitHub issue payloads with optional webhook headers
- an optional FastAPI control plane with both dev ingestion and webhook-style issue endpoints
- a local execution engine that prepares a git-backed repo workspace from a configured repository source, applies a registered deterministic patch strategy, runs validation commands, prepares local commits, supports controlled branch publication, and feeds provider-aware PR publication seams
- diff-producing edit primitives for patched files
- unit tests for the control path

## Why This Scope

The reports consistently recommend starting with a code-governance / security-fix agent instead of a generic assistant. The MVP in this repo keeps the boundary tight:

- single repository task flow
- local execution only
- human approval before code execution
- auditability from day one
- GitHub integration modeled first through issue-event ingestion, webhook-style metadata, delivery idempotency, conflict surfacing, reviewer summaries, review actions, and PR draft preparation

Out of scope for the first iteration:

- multi-tenant SaaS
- remote sandboxes
- real LLM calls
- real GitHub App auth and live webhook delivery from GitHub
- automatic PR publication to a live repository

## Repository Layout

```text
.github/workflows/   CI
docs/                Product + architecture decisions
fixtures/repos/      Local demo repositories used for execution tests
reports/             Research source material
samples/issues/      Demo findings/issues
samples/github/      Sample GitHub issue event payloads
src/fixflow/         Core package
tests/               Unit tests
```

## Quickstart

Run the tests:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -t .
```

Run the SQL demo workflow:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow demo samples/issues/sql_injection.json
```

Run the dependency-upgrade demo workflow:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow demo samples/issues/dependency_upgrade.json
```

You can also step through the flow manually:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow create samples/issues/sql_injection.json
python -m fixflow approve <task-id> --comment "Looks safe to run."
python -m fixflow reject <task-id> --reason "Needs manual review first."
python -m fixflow resubmit <task-id> --note "Addressed reviewer concerns."
python -m fixflow execute <task-id>
python -m fixflow publish <task-id>
python -m fixflow retry-publish <task-id> --note "Configured push credential."
python -m fixflow publish-pr <task-id>
python -m fixflow retry-publish-pr <task-id> --note "Configured PR credential."
python -m fixflow complete <task-id>
python -m fixflow audit <task-id>
python -m fixflow show <task-id>
python -m fixflow review-queue
python -m fixflow review-show <task-id>
```

List all known tasks:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow list
```

## Repository Source Registry

FixFlow has a project-level repository registry under `.fixflow/repositories/`.

You can register a source once and let future issues resolve it by repository name:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow repo-add acme/demo-api --provider github-demo --local-path fixtures/repos/demo_api --ref main
python -m fixflow repo-show acme/demo-api
python -m fixflow repo-list
```

Registered sources can define:

- `repository_clone_url` for git-backed sources
- `clone_url_template` for provider-managed sources that need to derive a clone URL from `{repository}`, `{repository_owner}`, or `{repository_name}`
- `local_repository_path` for local fixture/demo sources
- `repository_ref` for the default branch or ref
- `clone_strategy` as `auto`, `copy`, or `git_clone`
- `allow_network_clone` to explicitly permit remote `git clone` for registered sources
- `credential_env_var` and `require_credential` to declare a credential boundary before remote clone execution
- `allow_branch_push`, `publish_credential_env_var`, and `require_publish_credential` to declare whether FixFlow may publish a prepared branch and which env boundary gates that action
- `allow_pr_publication`, `pr_publication_mode`, `pr_credential_env_var`, `require_pr_credential`, and `pr_base_branch` to declare whether FixFlow may publish a PR, how it should do so, and which base branch/env boundary applies

If an issue omits inline source fields but its `repository` matches a registered source, FixFlow hydrates the task automatically before planning and execution. Registered sources now also carry clone policy, clone URL templates, and credential boundaries, so the execution layer can distinguish local copy semantics from provider-managed clone intent.

Example provider-style registration:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow repo-add acme/demo-api --provider github-managed --clone-url-template 'https://example.com/{repository}.git' --clone-strategy git_clone --allow-network-clone --credential-env FIXFLOW_GITHUB_TOKEN --require-credential --allow-branch-push --publish-credential-env FIXFLOW_GITHUB_PUSH_TOKEN --require-publish-credential --allow-pr-publication --pr-publication-mode record_only --pr-credential-env FIXFLOW_GITHUB_PR_TOKEN --require-pr-credential --pr-base-branch main
```

When you pass a template with `{...}` placeholders in PowerShell, quote the value so the shell does not strip the braces.

## GitHub Issue Ingestion

FixFlow can ingest a GitHub issue-style event payload and turn it into a patch task.

Example:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow repo-add acme/demo-api --provider github-demo --local-path fixtures/repos/demo_api --ref main
python -m fixflow ingest-github samples/github/issues/sql_injection_opened.json --delivery-id demo-421
```

If `FIXFLOW_GITHUB_WEBHOOK_SECRET` or `GITHUB_WEBHOOK_SECRET` is configured, you can also pass a GitHub-style signature:

```powershell
$env:PYTHONPATH = "src"
$env:FIXFLOW_GITHUB_WEBHOOK_SECRET = "topsecret"
python -m fixflow ingest-github samples/github/issues/sql_injection_opened.json --delivery-id demo-421 --signature <sha256-signature>
```

The GitHub adapter and service layer will:

- validate webhook event semantics for the MVP (`issues` with `opened` or `reopened`)
- optionally verify `X-Hub-Signature-256` against the raw webhook body when a secret is configured
- read `repository.full_name`
- map `issue.number`, `issue.title`, `issue.body`, and label names into an internal `IssueRef`
- derive a severity from labels or known security markers
- capture `delivery`, `action`, `sender`, and signature status in task audit history
- persist delivery records under `.fixflow/deliveries/`
- deduplicate repeated deliveries so GitHub retries return the existing task instead of creating a new one
- persist delivery conflict counters and the latest conflict detail when the same delivery id is reused with a mismatched payload
- let `TaskService` resolve the repository source from the registry before creating the task

You can inspect recorded deliveries with:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow delivery-list
python -m fixflow delivery-show demo-421
python -m fixflow delivery-ack demo-421 --note "Reviewed duplicate delivery metadata."
```

`delivery-show` now includes both replay and conflict metadata, including `attempt_count`, `conflict_count`, `last_conflict_detail`, and conflict acknowledgement fields.

## Reviewer Surfaces

FixFlow now exposes a derived reviewer/operator surface on top of tasks, deliveries, and audit history.

You can list active review work with:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow review-queue
python -m fixflow review-queue --state waiting_for_approval
python -m fixflow review-queue --delivery-conflict-status pending --needs-attention yes
python -m fixflow review-queue --publication-status pending
python -m fixflow review-queue --publication-status failed
python -m fixflow review-queue --publication-failure-category credential_missing
python -m fixflow review-queue --publication-next-action configure_publication_credential
python -m fixflow review-queue --publication-doctor-action verify_remote_publication_target
python -m fixflow review-queue --publication-run-state ready_now
python -m fixflow review-queue --pr-publication-status published
python -m fixflow review-queue --pr-publication-status failed
python -m fixflow review-queue --pr-publication-next-action publish_pull_request
python -m fixflow review-queue --pr-publication-doctor-action verify_github_repo_access
python -m fixflow review-queue --pr-publication-run-state fix_then_run
python -m fixflow review-queue --attention-flag delivery_replayed --replayed-only --repository acme/demo-api --severity high
```

And inspect a curated packet for one task with:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow review-show <task-id>
```

The review queue summarizes state, delivery retry/conflict counts, acknowledgement status, derived `delivery_conflict_status`, `publication_status`, and `pr_publication_status`, replay flags, latest audit action, latest branch/PR publication failures, publication attempt counts, failure categories, retry-ready flags, explicit next-action keys/messages, doctor-action keys/messages, derived branch/PR publication run-state summaries, preflight status/blocker counts, latest retry-request events, patch strategy, branch name, and attention flags. Publication status filters now accept `pending`, `failed`, `published`, `none`, and `any`, and the derived attention flags include `publication_failed` and `pr_publication_failed` when publish steps are blocked after validation succeeds. You can filter it by state, attention flags, `needs_attention`, `delivery_conflict_status`, `publication_status`, `pr_publication_status`, `publication_failure_category`, `pr_publication_failure_category`, `publication_next_action`, `pr_publication_next_action`, `publication_doctor_action`, `pr_publication_doctor_action`, `publication_run_state`, `pr_publication_run_state`, replay status, repository, and severity. The review packet adds issue context, plan steps, recent audit events, latest reviewer decision, execution summaries, PR draft data, publication results, publication attempt history, structured branch/PR publication preflight reports, latest publication failures, failure categories, next-action guidance, doctor guidance, derived run-state guidance, retry-ready state, latest retry-request metadata, and a short review checklist.

Reviewer actions available today:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow approve <task-id> --comment "Looks safe to run."
python -m fixflow reject <task-id> --reason "Needs manual review first."
python -m fixflow resubmit <task-id> --note "Addressed reviewer concerns."
python -m fixflow delivery-ack <delivery-id> --note "Reviewed duplicate delivery metadata."
```

## Real Local Execution

Each issue can point at a repository source in one of two ways:

- inline on the issue itself with `repository_clone_url` or `local_repository_path`
- indirectly through the repository registry using only the issue's `repository` field

When you run `execute` or `demo`, FixFlow will:

1. create a task workspace under `.fixflow/workspaces/`
2. resolve clone policy and any registered clone URL template from the configured repository source
3. enforce any required credential env boundary before remote clone execution
4. prepare `workspace/repo` from the configured repository source
5. preserve or initialize git metadata for that workspace copy
6. create a task branch such as `fixflow/<task-id>-<issue-id>`
7. choose the first matching deterministic patch strategy
8. apply the patch to the repo copy using reusable edit primitives
9. generate per-file edit records, line-change stats, a combined unified diff, and git diff/status summaries
10. run the validation command there
11. capture exit code, stdout, stderr, changed files, patch strategy name, edit records, diff stats, git metadata, repository provenance, unified diff, and the prepared repository path
12. when validation succeeds, create a local FixFlow commit on the task branch and capture its SHA, message, author, and post-commit git status
13. move the task to `pr_ready` on success or `failed` on setup/validation failure

The source fixtures intentionally start in vulnerable or outdated states; patches are only applied inside the task workspace copies.

Once a task reaches `pr_ready`, you can optionally publish the prepared branch to the configured repository source:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow publish-check <task-id>
python -m fixflow publish-doctor <task-id>
python -m fixflow publish <task-id>
python -m fixflow retry-publish <task-id> --note "Configured push credential and retrying."
```

`publish-check` runs a structured preflight over task state, prepared commit, target resolution, credential availability, and git readiness before you attempt publication.

`publish-doctor` turns that preflight into operator-facing remediation guidance with recommended commands, next steps, and live probes such as local git checks and remote target reachability for the current blocker category.

If branch publication fails, `retry-publish` records an explicit retry request in audit history before attempting the publish again.

Publication uses the repository-source branch-push policy:

- `allow_branch_push` must be enabled on the registered source
- `publish_credential_env_var` / `require_publish_credential` are enforced before push
- FixFlow tries a real `git push --set-upstream` first
- for local filesystem git targets in this Windows environment, it falls back to a controlled local publication path that copies only missing git objects and updates the branch ref without mutating the source workspace

Once a branch has been published, you can optionally publish the PR itself:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow publish-pr-check <task-id>
python -m fixflow publish-pr-doctor <task-id>
python -m fixflow publish-pr <task-id>
python -m fixflow retry-publish-pr <task-id> --note "Configured PR credential and retrying."
```

`publish-pr-check` runs the same kind of preflight for PR publication, including branch availability, PR draft readiness, publication mode, credential availability, and `gh` readiness when `github_cli` is configured.

`publish-pr-doctor` turns that preflight into operator-facing remediation guidance with recommended commands, next steps, and live probes such as GitHub CLI auth and repository access checks for the current PR blocker category.

If PR publication fails, `retry-publish-pr` records an explicit retry request in audit history before attempting PR publication again.

Current PR publication modes:

- `record_only`: records a provider-aware PR publication result locally for audit/review handoff
- `github_cli`: uses `gh pr create` for live PR creation when `gh` and network access are available

PR publication enforces the repository-source PR policy:

- `allow_pr_publication` must be enabled on the registered source
- `pr_publication_mode` selects the publication strategy
- `pr_credential_env_var` / `require_pr_credential` are enforced before provider-side publication
- in `github_cli` mode, FixFlow bridges the configured credential env into `GH_TOKEN` for the `gh` subprocess when needed
- `pr_base_branch` defaults to the source ref or `main` when not explicitly configured

Current built-in strategies:

- `sql_injection_parameterization`
- `dependency_version_upgrade`

Current built-in edit operations:

- `replace_text`
- `replace_pattern`
- `insert_after` / `insert_before`
- `delete_text`

## Optional API Layer

The repository includes `fixflow.api.app`. Once dependencies are installed, you can start the API with:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow.api.app
```

Implemented endpoints:

- `GET /healthz`
- `GET /repositories`
- `POST /repositories`
- `GET /repositories/{repository_name}`
- `GET /deliveries`
- `GET /deliveries/{delivery_id}`
- `POST /deliveries/{delivery_id}/acknowledge`
- `GET /review/queue`
  Query params: `state`, `attention_flag`, `needs_attention`, `delivery_conflict_status`, `publication_status` (`pending|failed|published|none|any`), `pr_publication_status` (`pending|failed|published|none|any`), `publication_failure_category`, `pr_publication_failure_category`, `publication_next_action`, `pr_publication_next_action`, `replayed_only`, `repository`, `severity`
- `GET /review/tasks/{task_id}`
- `GET /tasks/{task_id}/publish-check`
- `GET /tasks/{task_id}/publish-doctor`
- `GET /tasks/{task_id}/publish-pr-check`
- `GET /tasks/{task_id}/publish-pr-doctor`
- `GET /tasks`
- `POST /tasks`
- `POST /ingest/github`
- `POST /webhooks/github/issues`
- `GET /tasks/{task_id}`
- `GET /tasks/{task_id}/audit`
- `POST /tasks/{task_id}/approve`
- `POST /tasks/{task_id}/reject`
- `POST /tasks/{task_id}/resubmit`
- `POST /tasks/{task_id}/execute`
- `POST /tasks/{task_id}/publish`
- `POST /tasks/{task_id}/retry-publish`
- `POST /tasks/{task_id}/publish-pr`
- `POST /tasks/{task_id}/retry-publish-pr`
- `POST /tasks/{task_id}/complete`

## What Exists Today

- `TaskState` workflow with approval, rejection, and execution gates
- `JsonTaskStore` for local persistence and task listing
- `JsonRepositorySourceStore` for repository-source registration and lookup
- `JsonGitHubDeliveryStore` for webhook delivery persistence, replay inspection, conflict inspection, and operator acknowledgements
- `AuditLog` for append-only task history and history reads
- `WorkspaceManager` for per-task local workspaces
- strategy-based deterministic patching with multiple built-in patch strategies
- reusable edit primitives for exact replacement, pattern replacement, insertion, and deletion
- structured `FileEdit` records with per-edit line-change stats and a task-level `DiffStats` summary
- `LocalExecutionEngine` for repository-source preparation, task-branch setup, patching, and command execution
- support for configured git-source workspaces, template-derived provider clone URLs, and plain local fixture copies
- git-backed execution metadata including branch name, `git status`, `git diff --stat`, prepared local commit details, published-branch metadata, and published-PR metadata when available
- execution-level `RepositoryProvenance` describing provider, source kind, requested ref, preparation mode, clone strategy, network-clone policy, and credential-boundary status
- `GitHubIssueAdapter` for issue fixtures, issue-event/webhook ingestion, signature-aware validation, provenance-aware PR draft generation, and provider-aware PR publication results
- `TaskService` methods that resolve repository sources, persist the resolved source on tasks, record webhook deliveries, deduplicate retries, surface and acknowledge delivery conflicts, record approval comments, rejection reasons, resubmission notes, publish prepared branches and PRs under repository-source policy, emit repository-prepared / prepared-commit / published / pr-published audit events, and derive reviewer-facing queue/packet summaries with filterable delivery triage, publication metadata, failure categorization, next-action guidance, and structured publication preflight reports

## Next Build Steps

1. Turn the verified `github_cli` publication seam into authenticated live GitHub branch push + PR creation.
2. Replace the rule-based planner with model-backed planning and patch generation.
3. Add a lightweight reviewer console on top of the review-oriented API layer.

More detail lives in [docs/mvp.md](docs/mvp.md), [docs/architecture.md](docs/architecture.md), and [docs/roadmap.md](docs/roadmap.md).

## License

FixFlow is available under the [MIT License](LICENSE).

## Project Hygiene

- Contribution guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- Security policy: [SECURITY.md](SECURITY.md)

The repository is public-ready from a workflow perspective, but license selection is still a maintainer decision and is not set in this repo yet.













