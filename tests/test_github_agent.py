"""Tests for GitHub Agent (per SPEC.md §8)."""

import unittest
from db.session import init_db, SessionLocal
from db.models import GitHubReview
from llm.base import LLMProvider
from agents.github_agent import GitHubAgent


class DummyLLM(LLMProvider):
    def check_status(self):
        return {"online": True, "provider": "dummy"}

    def generate(self, messages, system_prompt=None, temperature=0.7, json_mode=False):
        return """
### 1. Executive Summary & Health Score (9/10)
Solid modern project with clean modular architecture.

### 2. Architecture & File Organization
Well-structured directories separating agents, db, and dashboard.

### 3. Dependencies & Tooling
Standard Python dependencies managed via requirements.txt.

### 4. Testing & CI/CD Status
Unit tests in tests/ covering core business flows.

### 5. Priority Action Items
1. Add more test coverage for edge cases.

### 6. Recommended Branch Name
`feat/architecture-enhancement`
"""


class TestGitHubAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.db = SessionLocal()
        self.agent = GitHubAgent(llm=DummyLLM())

    def tearDown(self):
        self.db.close()

    def test_local_or_mock_repo_audit(self):
        """Verify GitHubAgent inspects directory and writes report to github_reviews."""
        result = self.agent.execute("Review current directory .", db=self.db)
        self.assertEqual(result["status"], "success")
        
        # Verify stored in DB
        rev_id = result["review_id"]
        review = self.db.query(GitHubReview).filter(GitHubReview.id == rev_id).first()
        self.assertIsNotNone(review)
        self.assertTrue(bool(review.human_summary))
        self.assertIn("(.)", result["repo"])

    def test_target_repo_dot_resolution_and_telemetry(self):
        """Verify standalone dot paths resolve cleanly without stripping to empty strings."""
        self.assertEqual(self.agent._resolve_target_repo("Review repository .", None), ".")
        self.assertEqual(self.agent._resolve_target_repo("Audit ./tests.", None), "./tests")
        self.assertEqual(self.agent._resolve_target_repo("Inspect ..", None), "..")

        telemetry = self.agent.github_tools.inspect_local_repo(".")
        self.assertTrue(telemetry.get("is_local"))
        self.assertTrue(telemetry.get("has_tests"))
        self.assertIn("has_env_example", telemetry)
        self.assertIn("has_gitignore", telemetry)
        self.assertIn("test_files", telemetry)
        self.assertIn("git_branch", telemetry)
        self.assertEqual(telemetry.get("git_branch"), "main")
        self.assertGreater(telemetry.get("python_files_count", 0), 5)

    def test_github_write_action_triggers_approval_gate(self):
        """Verify write intents (create branch / open PR) queue safety approvals per §11."""
        from db.models import Approval
        result = self.agent.execute("Review . and create branch feat/new-tests", db=self.db)
        self.assertIn("approval_request", result)
        req = result["approval_request"]
        self.assertEqual(req["status"], "pending_approval")
        self.assertEqual(req["action_type"], "github_branch_create")

        app = self.db.query(Approval).filter(Approval.id == req["approval_id"]).first()
        self.assertIsNotNone(app)
        self.db.delete(app)
        self.db.commit()

    def test_inspect_local_repo_ignores_vendor_dirs(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (root / ".venv").mkdir()
            (root / ".venv" / "dep.py").write_text("x = 1\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "ignored.py").write_text("y = 2\n", encoding="utf-8")
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "cache.py").write_text("z = 3\n", encoding="utf-8")

            telemetry = self.agent.github_tools.inspect_local_repo(str(root))
            self.assertEqual(telemetry["python_files_count"], 1)

    def test_list_user_repos_handles_non_list_response(self):
        from unittest.mock import MagicMock, patch

        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {"message": "unexpected"}
        with patch("tools.github_tools.requests.get", return_value=mock_resp):
            res = self.agent.github_tools.list_user_repos("p4prince2")
            self.assertEqual(len(res), 1)
            self.assertIn("error", res[0])

    def test_github_url_strips_git_suffix(self):
        resolved = self.agent._resolve_target_repo("Audit https://github.com/p4prince2/job-agent-local.git", None)
        self.assertEqual(resolved, "p4prince2/job-agent-local")


if __name__ == "__main__":
    unittest.main()
