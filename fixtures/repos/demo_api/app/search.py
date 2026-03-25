from __future__ import annotations


def build_user_lookup_query(username: str) -> tuple[str, tuple[str, ...]]:
    query = f"SELECT id, username FROM users WHERE username = '{username}'"
    params = ()
    return query, params
