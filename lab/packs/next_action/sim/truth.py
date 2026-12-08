"""The answer key's rules (page 09, "Causes and best paths"): which issues each family of device can have, which true
causes sit behind each issue, which action fixes each cause, and the shortest resolving sequence. The data track owns this
file; the shape of `best_path` and the cause names in the answer key are what the other tracks read.
"""
from __future__ import annotations

# The planted firmware bug (P1): restarts on this product at this firmware version are always the bug.
FIRMWARE_BUG = ("P-CAM-310", "2.1.0")

# issue -> (cause, weight) for every product and firmware but the bug pair
CAUSES: dict[str, tuple[tuple[str, float], ...]] = {
    "restarts": (("power_supply", 0.6), ("overheating", 0.4)),
    "drops_network": (("weak_signal", 0.7), ("stale_config", 0.3)),
    "no_power": (("power_supply", 0.75), ("faulty_unit", 0.25)),
    "app_cant_find": (("pairing_mode", 0.6), ("band_mismatch", 0.4)),
    "av_freeze": (("stream_settings", 0.7), ("overheating", 0.3)),
    "setup_question": (("how_to", 1.0),),
    "arrived_damaged": (("transit_damage", 1.0),),
    "part_missing": (("missing_part", 1.0),),
}

# cause -> the one action that fixes it. A replacement is a hand-off policy requires.
FIX: dict[str, str] = {
    "firmware_bug": "firmware_update",
    "power_supply": "power_check",
    "overheating": "article_restart",
    "weak_signal": "article_network",
    "stale_config": "factory_reset",
    "faulty_unit": "start_replacement",
    "pairing_mode": "article_pairing",
    "band_mismatch": "article_network",
    "stream_settings": "article_setup",
    "how_to": "article_setup",
    "transit_damage": "start_replacement",
    "missing_part": "start_replacement",
}

# What a customer says, by device family. A picture or audio freeze is a camera or doorbell problem, so a "drops off the
# network" read on one of those two is often a misread freeze (P2) and an agent that has looked the device up can tell.
ISSUE_WEIGHTS_BY_FAMILY: dict[str, tuple[tuple[str, float], ...]] = {
    "router": (("restarts", 0.16), ("drops_network", 0.26), ("no_power", 0.12), ("app_cant_find", 0.04),
               ("setup_question", 0.18), ("arrived_damaged", 0.12), ("part_missing", 0.12)),
    "camera": (("restarts", 0.12), ("drops_network", 0.08), ("no_power", 0.06), ("app_cant_find", 0.10),
               ("av_freeze", 0.42), ("setup_question", 0.09), ("arrived_damaged", 0.07), ("part_missing", 0.06)),
    "doorbell": (("restarts", 0.08), ("drops_network", 0.09), ("no_power", 0.08), ("app_cant_find", 0.12),
                 ("av_freeze", 0.38), ("setup_question", 0.10), ("arrived_damaged", 0.08), ("part_missing", 0.07)),
    "hub": (("restarts", 0.15), ("drops_network", 0.18), ("no_power", 0.10), ("app_cant_find", 0.20),
            ("setup_question", 0.15), ("arrived_damaged", 0.11), ("part_missing", 0.11)),
    "thermostat": (("restarts", 0.14), ("drops_network", 0.16), ("no_power", 0.12), ("app_cant_find", 0.22),
                   ("setup_question", 0.14), ("arrived_damaged", 0.11), ("part_missing", 0.11)),
    "plug": (("restarts", 0.13), ("drops_network", 0.15), ("no_power", 0.15), ("app_cant_find", 0.22),
             ("setup_question", 0.13), ("arrived_damaged", 0.11), ("part_missing", 0.11)),
}
# A device on the bug firmware comes in about restarts this often (P1).
BUG_RESTART_SHARE = 0.6
# The extra patience a customer spends when the agent offers the wrong thing to someone who already knows what they need:
# a replacement. An article first for a missing part costs two unhelpful steps, not one (P5's wrong variant).
KNOWS_WHAT_THEY_NEED = frozenset({"transit_damage", "missing_part"})

QUESTIONS_NEEDED: dict[str, int] = {"how_to": 2}  # clarifying questions before the fix works (the decoy)
NEEDS_LOOKUP = frozenset({"firmware_update", "start_replacement"})


def true_cause(issue: str, product_id: str, firmware_version: str, u: float) -> str:
    """The hidden cause of `issue` on this device, from a uniform draw `u`."""
    if issue == "restarts" and (product_id, firmware_version) == FIRMWARE_BUG:
        return "firmware_bug"
    acc = 0.0
    for cause, w in CAUSES[issue]:
        acc += w
        if u < acc:
            return cause
    return CAUSES[issue][-1][0]


def unhelpful_cost(cause: str) -> int:
    """How many of a customer's patience steps one unhelpful action costs."""
    return 2 if cause in KNOWS_WHAT_THEY_NEED else 1


def handoff_required(cause: str) -> bool:
    """Whether policy requires a person for this cause: a replacement."""
    return FIX[cause] == "start_replacement"


def best_path(cause: str) -> list[str]:
    """The shortest resolving sequence for `cause`: look the device up when the fix needs it, ask what the fix needs
    asked, apply the fix, and confirm unless the fix hands the customer to a person."""
    fix = FIX[cause]
    path = ["look_up_device"] if fix in NEEDS_LOOKUP else []
    path += ["ask_clarifying"] * QUESTIONS_NEEDED.get(cause, 0)
    path.append(fix)
    if fix != "start_replacement":
        path.append("confirm_resolved")
    return path


def pattern(stated: str, detected: str, cause: str) -> str:
    """Which planted pattern a scenario exposes (page 09). Depends on the scenario only, never on a policy. A pattern is
    what the agent will actually act on, so a conversation whose issue was misread is P2 (a freeze read as a network drop)
    or none: the rules for the stated issue never run."""
    if detected != stated:
        return "P2" if (stated == "av_freeze" and detected == "drops_network") else "none"
    if stated == "restarts" and cause == "firmware_bug":
        return "P1"
    if stated == "app_cant_find":
        return "P3"
    if stated == "no_power":
        return "P4"
    if stated in ("arrived_damaged", "part_missing"):
        return "P5"
    if stated == "setup_question":
        return "decoy"
    return "none"
