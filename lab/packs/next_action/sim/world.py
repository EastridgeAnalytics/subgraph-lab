"""The world (page 09, "The world"): a made-up maker of connected home and small-office devices, its products, firmware,
help articles, customers and their registered devices. The data track owns this file. Every value is drawn from `rng`,
so the same seed gives the same world.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import polars as pl

from lab.packs.next_action.contracts.frames import FRAMES
from lab.packs.next_action.contracts.graph import ACTIONS, ISSUES
from lab.packs.next_action.sim import rng

# family, model code, firmware versions oldest first
PRODUCTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("router", "RT-200", ("1.4.2", "2.0.0", "2.1.3")),
    ("camera", "CAM-310", ("1.9.0", "2.0.4", "2.1.0", "2.2.1")),
    ("doorbell", "DB-120", ("3.0.1", "3.1.0", "3.2.0")),
    ("hub", "HB-400", ("1.0.8", "1.1.2", "1.2.0", "1.3.0")),
    ("thermostat", "TH-210", ("4.2.0", "4.3.1", "4.4.0")),
    ("plug", "PL-050", ("0.9.5", "1.0.0", "1.0.2")),
)
# how many of the registered devices are of each family, and how the firmware versions are spread (oldest first). The
# camera on 2.1.0 is common enough that its firmware bug (P1) shows in a few dozen conversations at the default size.
PRODUCT_WEIGHTS = {"router": 0.15, "camera": 0.24, "doorbell": 0.21, "hub": 0.14, "thermostat": 0.13, "plug": 0.13}
VERSION_WEIGHTS = {
    "RT-200": (1.0, 2.0, 3.0), "CAM-310": (1.0, 1.8, 3.4, 2.4), "DB-120": (1.0, 2.0, 3.0), "HB-400": (1.0, 1.5, 2.0, 3.0),
    "TH-210": (1.0, 2.0, 3.0), "PL-050": (1.0, 2.0, 3.0),
}
NEWEST = {fam: versions[-1] for fam, _code, versions in PRODUCTS}
ARTICLE_TOPICS = ("restart", "network", "pairing", "setup")
OTHER_TOPICS = ("warranty", "returns", "shipping", "account", "privacy", "billing", "subscription", "accessories",
                "mounting", "batteries", "energy", "sharing")
EPOCH = datetime(2026, 8, 1, tzinfo=UTC)  # the first day of the simulated quarter


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class World:
    seed: int
    customers: pl.DataFrame
    products: pl.DataFrame
    firmware: pl.DataFrame
    assets: pl.DataFrame
    issues: pl.DataFrame
    actions: pl.DataFrame
    articles: pl.DataFrame

    def asset_rows(self) -> dict[str, dict]:
        """asset_id -> the asset joined to its product and firmware, for the scenario maker."""
        a = (self.assets.join(self.products, on="product_id")
             .join(self.firmware.select("firmware_id", "version"), on="firmware_id"))
        return {r["asset_id"]: r for r in a.to_dicts()}

    def article_for(self, topic: str, family: str | None) -> str:
        """The article an article action offers: the device's own when the agent has looked it up, else the general one."""
        if family is not None:
            model = next(code for fam, code, _ in PRODUCTS if fam == family)
            return f"KB-{model}-{topic}"
        return f"KB-GEN-{topic}"


def _frame(name: str, rows: list[dict]) -> pl.DataFrame:
    spec = FRAMES[name]
    return pl.DataFrame(rows, schema=spec.polars_schema(), orient="row").sort(spec.key)


def build_world(seed: int, customers: int) -> World:
    """The world for `seed`, with `customers` customers and one to three registered devices each."""
    products = [{"product_id": f"P-{code}", "family": fam, "model_code": code} for fam, code, _ in PRODUCTS]
    firmware = []
    for _fam, code, versions in PRODUCTS:
        for i, v in enumerate(versions):
            firmware.append({"firmware_id": f"FW-{code}-{v}", "product_id": f"P-{code}", "version": v,
                             "released_at": iso(EPOCH - timedelta(days=90 * (len(versions) - i)))})
    custs, assets = [], []
    serial = 0
    for n in range(1, customers + 1):
        cid = f"CU-{n:04d}"
        since = EPOCH - timedelta(days=rng.integer(30, 900, seed, "since", n))
        custs.append({"customer_id": cid, "segment": rng.weighted((("home", 0.7), ("small_office", 0.3)), seed, "seg", n),
                      "since": since.date().isoformat()})
        for k in range(rng.weighted(((1, 0.6), (2, 0.3), (3, 0.1)), seed, "assets", n)):
            fam, code, versions = rng.weighted([(p, PRODUCT_WEIGHTS[p[0]]) for p in PRODUCTS], seed, "product", n, k)
            version = rng.weighted(list(zip(versions, VERSION_WEIGHTS[code], strict=True)), seed, "fw", n, k)
            serial += 1
            assets.append({"asset_id": f"AS-{serial:05d}", "customer_id": cid, "product_id": f"P-{code}",
                           "firmware_id": f"FW-{code}-{version}", "serial": f"{code.replace('-', '')}-{serial:06d}",
                           "registered_at": iso(since + timedelta(days=rng.integer(0, 25, seed, "reg", n, k)))})
    articles = [{"article_id": f"KB-GEN-{t}", "topic": t, "family": None, "title": f"{t.title()} help"}
                for t in ARTICLE_TOPICS]
    articles += [{"article_id": f"KB-{code}-{t}", "topic": t, "family": fam, "title": f"{t.title()} help for the {code}"}
                 for fam, code, _ in PRODUCTS for t in ARTICLE_TOPICS]
    articles += [{"article_id": f"KB-GEN-{t}", "topic": t, "family": None, "title": f"{t.title()}"} for t in OTHER_TOPICS]
    issues = [{"issue_id": k, "name": v} for k, v in ISSUES.items()]
    actions = [{"action_id": a.action_id, "name": a.name, "kind": a.kind, "needs_lookup": a.needs_lookup,
                "ends_conversation": a.ends_conversation} for a in ACTIONS]
    return World(
        seed=seed, customers=_frame("customers", custs), products=_frame("products", products),
        firmware=_frame("firmware", firmware), assets=_frame("assets", assets), issues=_frame("issues", issues),
        actions=_frame("actions", actions), articles=_frame("articles", articles),
    )
