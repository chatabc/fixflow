import unittest

from fixflow.domain.models import IssueRef
from fixflow.runtime.planner import RuleBasedPlanner


class PlannerTests(unittest.TestCase):
    def test_sql_injection_issue_gets_parameterization_step(self) -> None:
        planner = RuleBasedPlanner()
        issue = IssueRef(
            provider="github",
            repository="acme/demo-api",
            external_id="GHSA-2026-DEMO-001",
            title="Sanitize request input before SQL query construction",
            description="SQL query is built with string interpolation.",
            severity="high",
            labels=["security", "sql-injection"],
        )

        plan = planner.generate(issue)

        self.assertEqual(len(plan), 3)
        self.assertIn("parameter", plan[1].detail.lower())

    def test_dependency_issue_gets_upgrade_plan(self) -> None:
        planner = RuleBasedPlanner()
        issue = IssueRef(
            provider="github",
            repository="acme/dependency-service",
            external_id="GHSA-2026-DEMO-DEP-001",
            title="Upgrade vulnerable dependency pin in requirements",
            description="Dependency scanning reported that requests==2.25.0 should be upgraded.",
            severity="medium",
            labels=["dependency-upgrade", "supply-chain"],
        )

        plan = planner.generate(issue)

        self.assertEqual(len(plan), 3)
        self.assertIn("dependency", plan[1].detail.lower())


if __name__ == "__main__":
    unittest.main()
