"""Every Bolt driver the lab makes is quiet about the server's notifications (`lab.common.neo4j.QUIET`): on Neo4j 5.27
(Aura) a statement that names a relationship type the database does not have yet comes back with a notification the
driver logs at WARNING, and a first review printed a wall of them. Errors are not notifications, so they still raise.
The one place a driver is made is `neo4j_driver`; a scan holds the rest of `lab/` to it."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from lab.common import neo4j as lab_neo4j
from lab.settings import Settings

LAB = Path(__file__).resolve().parents[2] / "lab"


def captured(monkeypatch) -> list[dict]:
    from neo4j import GraphDatabase

    calls: list[dict] = []

    class Fake:
        def close(self):
            pass

    def driver(uri, **kwargs):
        calls.append({"uri": uri, **kwargs})
        return Fake()

    monkeypatch.setattr(GraphDatabase, "driver", driver)
    return calls


def test_the_lab_driver_is_quiet_about_notifications_and_takes_more_settings(monkeypatch):
    calls = captured(monkeypatch)
    s = Settings(NEO4J_URI="bolt://example:7687", NEO4J_PASSWORD="pw")
    lab_neo4j.neo4j_driver(s).close()
    lab_neo4j.neo4j_driver(s, connection_timeout=3.0).close()
    assert calls[0] == {"uri": "bolt://example:7687", "auth": ("neo4j", "pw"), "notifications_min_severity": "OFF"}
    assert calls[1]["connection_timeout"] == 3.0 and calls[1]["notifications_min_severity"] == "OFF"


def test_the_connect_check_makes_its_driver_in_the_one_place(monkeypatch):
    from lab.api.connection import check_connection
    from lab.contracts.api import ConnectTest

    calls = captured(monkeypatch)

    def no_server(*a, **k):
        raise OSError("no server here")

    monkeypatch.setattr("lab.api.connection._query_api", no_server)
    try:
        check_connection(ConnectTest(uri="bolt://elsewhere:7687", password="pw"))
    except OSError:
        pass
    assert calls and calls[0]["notifications_min_severity"] == "OFF" and calls[0]["connection_timeout"] > 0


def test_no_module_in_lab_makes_a_driver_of_its_own():
    made = [str(p.relative_to(LAB)) for p in LAB.rglob("*.py")
            if re.search(r"GraphDatabase\.driver\(", p.read_text(encoding="utf-8"))]
    assert made == [str(Path("common") / "neo4j.py")]


def test_the_installed_driver_takes_the_setting():
    from neo4j import GraphDatabase, NotificationMinimumSeverity

    assert NotificationMinimumSeverity(lab_neo4j.QUIET["notifications_min_severity"]) is NotificationMinimumSeverity.OFF
    driver = GraphDatabase.driver("bolt://127.0.0.1:1", auth=("neo4j", "x"), **lab_neo4j.QUIET)  # no connection yet
    driver.close()
    with pytest.raises(ValueError):
        NotificationMinimumSeverity("LOUDEST")
