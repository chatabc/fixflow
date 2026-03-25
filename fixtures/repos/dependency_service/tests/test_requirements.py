from pathlib import Path
import unittest


class DependencyPinTests(unittest.TestCase):
    def test_requests_version_is_upgraded(self) -> None:
        requirements = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("requests==2.31.0", requirements)
        self.assertNotIn("requests==2.25.0", requirements)


if __name__ == "__main__":
    unittest.main()
