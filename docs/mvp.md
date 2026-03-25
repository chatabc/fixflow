# MVP Definition

## Product Goal

FixFlow helps a development team take a security finding or repository issue and move it through a controlled patch workflow:

1. ingest a finding
2. generate a repair plan
3. request human approval
4. execute inside an isolated local workspace
5. record validation results
6. prepare a PR draft with audit history

## Primary User

- security engineer
- platform engineer
- open-source maintainer

## Problem We Solve First

The first release does not try to solve every software-engineering task. It solves one narrow, high-ROI problem:

> Turn a known security or code-quality finding into a controlled patch task with clear approvals and an auditable execution trail.

## MVP Capabilities

- single-task lifecycle management
- rule-based plan generation from an issue payload or GitHub issue-event payload
- explicit approval gate before execution
- append-only audit log per task
- local per-task workspace creation
- repository-source registry that maps repository names to executable sources and clone policy
- repository provenance capture so PR drafts and audits can explain where code came from, how it was prepared, and which clone policy was applied
- delivery-record persistence so GitHub webhook retries do not create duplicate tasks and conflicting retries remain inspectable
- GitHub adapter for local issue fixtures, issue-event ingestion, webhook-style validation, and PR draft preparation
- derived reviewer/operator queue and review-packet views built from task, audit, delivery, and execution data, including conflict-status and replay-aware filtering
- reviewer actions for approval comments, rejection reasons, resubmission notes, and delivery-conflict acknowledgement

## Non-Goals

- multi-repo orchestration
- live browser automation
- remote sandbox provisioning
- model experimentation UI
- role-based access control
- real GitHub App install flow

## Success Criteria For Week 1

- create a task from a demo issue
- generate a fix plan
- move the task through approval
- simulate execution and validation
- persist task and audit history to disk

## Success Criteria For Week 4

- FastAPI control plane exists
- GitHub webhook-style payload can create a task
- signature-aware local webhook semantics are supported for GitHub issue events
- webhook retries are deduplicated through delivery records
- delivery conflicts are inspectable through stored metadata and task audits
- reviewer/operator summaries can surface pending approvals, failures, rejections, delivery metadata, and PR-ready tasks
- reviewers can leave approval comments, rejection reasons, or resubmission notes, and operators can acknowledge delivery conflicts
- execution results carry repository provenance for audit and PR output
- repository execution adapter can prepare a workspace and run commands
- PR draft payload is generated from real task data
- a demo scenario can be replayed end to end
