"""A judge's path to next action (page 09): `compose.next-action.yaml` turns the example on in the lab and seeds the
conversations beside the bank in the bundled Neo4j, and leaves the default path (`compose.yaml` alone) as it was.
Read as YAML, no Docker: the live proof from a clean clone is in the join notes."""
from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]


def load(name: str) -> dict:
    return yaml.safe_load((REPO / name).read_text(encoding="utf-8"))


def test_the_default_compose_path_names_no_next_action():
    base = load("compose.yaml")
    assert "next-action-seed" not in base["services"]
    assert "LAB_PACKS" not in base["services"]["lab"].get("environment", {})
    assert "next_action" not in (REPO / "compose.yaml").read_text(encoding="utf-8").replace("next-action.yaml", "")
    assert base["services"]["lab"]["image"] == base["services"]["generate"]["image"] == "${LAB_IMAGE:-subgraph-lab:dev}"


def test_the_override_turns_next_action_on_and_seeds_it_beside_the_bank():
    over = load("compose.next-action.yaml")
    lab, seed = over["services"]["lab"], over["services"]["next-action-seed"]
    assert lab["environment"]["LAB_PACKS"] == "fraud,next_action"
    mount = lab["volumes"][0]
    volume, path, mode = mount.split(":")
    assert mode == "ro" and lab["environment"]["LAB_NEXT_ACTION_ANSWERS"] == path
    assert f"{volume}:{path}" in seed["volumes"] and volume in over["volumes"]
    assert seed["profiles"] == ["local"]  # it needs the bundled Neo4j, as the bank's seed does
    assert seed["depends_on"] == {"seed-schema": {"condition": "service_completed_successfully"}}
    assert seed["environment"]["LAB_NEXT_ACTION_SEED_ALONGSIDE"] == "fraud"
    assert seed["environment"]["NEO4J_URI"] == "bolt://neo4j:7687"
    command = seed["command"][-1]
    assert f"generate --size ${{LAB_NEXT_ACTION_SEED_SIZE:-default}} --seed ${{LAB_NEXT_ACTION_SEED:-42}} --out {path}" in command
    assert command.endswith(f"load --frames {path}")
    assert seed["image"] == "${LAB_IMAGE:-subgraph-lab:dev}"


def test_the_image_makes_the_mount_point_the_lab_user_can_write():
    """A named volume takes its first owner from the image's folder: /import exists in the image, owned by the lab's
    user, so the seed service (uid 1000) can write the frames there."""
    docker = (REPO / "Dockerfile").read_text(encoding="utf-8")
    assert "mkdir -p /data /import && chown lab /data /import" in docker and "USER 1000" in docker
