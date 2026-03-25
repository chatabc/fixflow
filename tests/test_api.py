import importlib.util
import unittest
from pathlib import Path

from fixflow.api.app import create_app


class ApiModuleTests(unittest.TestCase):
    def test_create_app_is_guarded_when_fastapi_is_missing(self) -> None:
        if importlib.util.find_spec("fastapi") is not None:
            self.skipTest("fastapi is installed; the missing-dependency guard is not applicable.")

        with self.assertRaises(RuntimeError):
            create_app(Path(".tmp-tests") / "api-missing")


if __name__ == "__main__":
    unittest.main()
