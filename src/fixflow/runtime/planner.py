from fixflow.domain.models import IssueRef, PlanStep


class RuleBasedPlanner:
    """Deterministic planner for demo and test scenarios."""

    def generate(self, issue: IssueRef) -> list[PlanStep]:
        issue_text = f"{issue.title} {issue.description}".lower()
        labels = {label.lower() for label in issue.labels}

        if "sql" in issue_text or "sql-injection" in labels:
            return [
                PlanStep(
                    key="inspect-query-construction",
                    title="Inspect query construction",
                    detail="Locate the unsafe string interpolation and identify the request inputs that reach SQL execution.",
                ),
                PlanStep(
                    key="parameterize-query",
                    title="Replace interpolation with parameter binding",
                    detail="Change the query path to use bound parameters and keep the existing functional behavior.",
                ),
                PlanStep(
                    key="validate-regression-surface",
                    title="Run targeted validation",
                    detail="Execute the most relevant tests for the affected endpoint and confirm the injection sink is removed.",
                ),
            ]

        if "dependency" in issue_text or "requirements" in issue_text or "dependency-upgrade" in labels:
            return [
                PlanStep(
                    key="inspect-vulnerable-pin",
                    title="Inspect vulnerable dependency pin",
                    detail="Locate the insecure dependency version and confirm the minimal safe upgrade target.",
                ),
                PlanStep(
                    key="upgrade-requirements-pin",
                    title="Upgrade dependency pin",
                    detail="Change the dependency specification to the expected safe version without widening scope.",
                ),
                PlanStep(
                    key="validate-dependency-upgrade",
                    title="Run dependency validation",
                    detail="Execute focused checks that confirm the repository now references the safe dependency version.",
                ),
            ]

        return [
            PlanStep(
                key="inspect-finding",
                title="Inspect the reported finding",
                detail="Review the referenced files and confirm the defect scope before editing code.",
            ),
            PlanStep(
                key="apply-minimal-fix",
                title="Apply the smallest safe fix",
                detail="Prefer the narrowest change that resolves the finding and preserves behavior.",
            ),
            PlanStep(
                key="validate-change",
                title="Validate the change",
                detail="Run focused verification and capture evidence for the PR draft.",
            ),
        ]
