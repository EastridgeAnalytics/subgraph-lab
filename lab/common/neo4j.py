"""The Bolt driver for the master graph: the fallback routes, the delta sample, retractions.

`neo4j_driver` is the one place the lab makes a driver. Every driver it makes is quiet about the server's notifications
(`QUIET`): a statement that names a label or relationship type the database does not have yet is not an error, and
Neo4j 5.27 (Aura) answers each such statement with a notification the driver logs at WARNING, so a first review of an
empty graph printed a wall of them. Errors are not notifications: they still raise.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from lab.settings import Settings, get_settings

QUIET: dict[str, Any] = {"notifications_min_severity": "OFF"}  # the server sends none; real errors still raise


def neo4j_driver(settings: Settings | None = None, **config: Any):
    """A driver for the master graph the settings name, quiet about notifications. `config` adds driver settings
    (timeouts, for example)."""
    from neo4j import GraphDatabase

    s = settings or get_settings()
    return GraphDatabase.driver(s.neo4j_uri, auth=(s.neo4j_username, s.neo4j_password), **{**QUIET, **config})


@contextmanager
def neo4j_session(settings: Settings | None = None):
    s = settings or get_settings()
    driver = neo4j_driver(s)
    try:
        with driver.session(database=s.neo4j_database) as session:
            yield session
    finally:
        driver.close()


def master_rows(query: str, params: dict | None = None, settings: Settings | None = None) -> list[dict]:
    """Read from the master graph over Bolt. Never used to write except by the push fallback and retractions."""
    with neo4j_session(settings) as session:
        return [r.data() for r in session.run(query, params or {})]
