"""Phase 0 scaffold verification tests (zero external dependencies)."""

from __future__ import annotations

import pathlib
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from alphaevolve_client import AlphaEvolveRestClient, sanitize_relative_path


class Phase0ScaffoldTest(unittest.TestCase):
    """Verify Phase 0 repository layout, config defaults, and AlphaEvolve client."""

    def test_expected_directories_exist(self) -> None:
        expected_dirs = [
            "domain/configs",
            "domain/scenarios",
            "experiments/slot_optimizer/data",
            "experiments/stand_gate_optimizer/data",
            "backend/mcp_solvers",
            "backend/agents",
            "frontend",
            "scripts",
            "artifacts",
            "tests",
        ]
        for rel in expected_dirs:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_dir(), f"Missing expected directory: {rel}")

    def test_env_example_contains_target_project_and_region(self) -> None:
        env_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("GCP_PROJECT_ID=sd-proj-382223", env_text)
        self.assertIn("GCP_REGION=asia-south1", env_text)
        self.assertIn("AE_ENGINE_ID=", env_text)

    def test_gitignore_protects_secrets_and_local_data(self) -> None:
        gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in (".env", ".venv/", "domain/scenarios/*.json", "*credentials*.json"):
            self.assertIn(entry, gitignore_text)

    def test_alphaevolve_client_builds_expected_base_path(self) -> None:
        client = AlphaEvolveRestClient(
            project_id="sd-proj-382223",
            engine_id="adani-airports-alphaevolve-engine",
            location="global",
        )
        self.assertEqual(client.base_url, "https://discoveryengine.googleapis.com")
        self.assertEqual(
            client.base_path,
            "projects/sd-proj-382223/locations/global/collections/default_collection/engines/adani-airports-alphaevolve-engine",
        )

    def test_sanitize_relative_path_blocks_traversal(self) -> None:
        self.assertEqual(sanitize_relative_path("solver.py"), "solver.py")
        with self.assertRaises(ValueError):
            sanitize_relative_path("../../etc/passwd")


if __name__ == "__main__":
    unittest.main()
