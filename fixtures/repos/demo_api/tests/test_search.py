import unittest

from app.search import build_user_lookup_query


class SearchSecurityTests(unittest.TestCase):
    def test_parameterized_query(self) -> None:
        query, params = build_user_lookup_query("alice")

        self.assertIn("%s", query)
        self.assertNotIn("alice", query)
        self.assertEqual(params, ("alice",))


if __name__ == "__main__":
    unittest.main()
