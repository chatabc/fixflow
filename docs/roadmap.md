# Roadmap

## Completed Foundation

- initialize repository and package structure
- define the task domain model and workflow
- create local persistence and audit logging
- support a replayable CLI demo flow
- add the first API control plane around the service layer
- add task listing and audit history reads
- replace simulated execution with a real local fixture execution path
- apply deterministic patches before validation
- emit structured file edits, task-level diff stats, and PR-ready diff summaries
- support two end-to-end demo scenarios: SQL injection repair and dependency upgrade
- add git-backed task branches and workspace status capture
- add repository-source registration and automatic issue-source resolution
- add GitHub issue-event ingestion for local payload files
- add webhook-style GitHub issue validation, optional signature verification, and audit metadata capture
- add repository provenance capture across execution results, audits, and PR draft output
- add persisted GitHub delivery records and retry-safe webhook deduplication
- add delivery conflict counters, latest-conflict metadata, and task-level conflict audits
- add derived review queue and review packet surfaces for reviewers/operators
- add approval comments, rejection reasons, and delivery-conflict acknowledgement actions
- add rejected-task resubmission back into the approval queue
- add filterable review-queue drilldowns for pending vs. acknowledged delivery conflicts
- add repository-source clone policy with network-clone boundaries and provenance output
- add template-driven repository clone URL hydration and credential-boundary enforcement for provider-managed sources
- add prepared local FixFlow commits and commit-aware review/PR metadata
- add controlled branch publication with publication-aware review/PR metadata
- add provider-aware PR publication seams with local record-only publication results
- add failure-aware review-queue drilldowns for branch-publication and PR-publication retries with derived attempt history, retry-request audits, failure categorization, next-action guidance, doctor-style remediation guidance, run-state summaries, publication preflight reports, and live environment probes for target reachability and provider access

## Next Milestones

### 1. GitHub Delivery Integration

- connect the new webhook-style seams to live GitHub delivery and retry semantics
- add GitHub App installation and authentication flow
- turn webhook delivery metadata into repository-aware ingestion policies

### 2. Provider Repository Access

- connect authenticated remote providers to the current template-driven clone seam
- turn the new controlled publication seams plus credential boundaries into real provider auth flows for clone, branch push, and PR publication
- continue carrying repository-source provenance through task execution and PR output for remote sources

### 3. Smarter Planning and Patching

- replace the rule-based planner with model-backed planning
- add model- or rule-assisted patch generation on top of the edit primitive layer
- build evaluation fixtures for plan quality and patch success rate

### 4. Reviewer Experience

- expose audit playback, delivery records, and diff review in a lightweight reviewer console
- improve API responses for patch previews, reviewer decisions, and execution summaries

## After MVP

- remote sandbox support
- RBAC and organization features
- experiment tracking and evaluation datasets
- multi-repo orchestration









