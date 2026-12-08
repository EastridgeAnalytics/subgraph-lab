"""The pack's graph: labels, keys, relationship types, the catalogues, and what the pack writes back (page 09, "The graph").

Nothing here is the payments core's. The labels never collide with the payments seed's (decision 58, tested). The
customer's own nodes are everything in `NODES`; the pack never creates or deletes one of them on the master graph. It
writes back through the lab's write-back engine (`lab/writeback`, the spec in `writeback/spec.py`): `map_*` and
`next_action_*` properties on `Conversation` nodes; its own `MapCluster`, `ReplayStep` and `NextActionRun` nodes; and the
relationships `SPLITS_INTO`, `HAS_MEMBER`, `HAS_REPLAY_STEP`, `REPLAY_NEXT`, `REPLAY_CHOSE` and the keyed `RECOMMENDED`
(decision 60). Every one carries the run id.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

NEXT_ACTION_PREFIX = "next_action_"


class NodeSpec(BaseModel):
    """One label: its key property, the generator frame its rows come from, and the frame columns it carries."""

    label: str
    key: str
    frame: str
    props: tuple[str, ...]


class RelSpec(BaseModel):
    """One relationship type between two labels, read from a frame's two key columns."""

    type: str
    start: str  # label
    end: str  # label
    frame: str
    start_col: str
    end_col: str


# ---- the customer's own nodes (what the generator writes and the loader loads) -----------------------------------
CUSTOMER, ASSET, PRODUCT, FIRMWARE = "Customer", "Asset", "Product", "Firmware"
CONVERSATION, TURN, ACTION, ISSUE, ARTICLE = "Conversation", "Turn", "Action", "Issue", "Article"

NODES: tuple[NodeSpec, ...] = (
    NodeSpec(label=CUSTOMER, key="customer_id", frame="customers", props=("customer_id", "segment", "since")),
    NodeSpec(label=PRODUCT, key="product_id", frame="products", props=("product_id", "family", "model_code")),
    NodeSpec(label=FIRMWARE, key="firmware_id", frame="firmware",
             props=("firmware_id", "product_id", "version", "released_at")),
    NodeSpec(label=ASSET, key="asset_id", frame="assets", props=("asset_id", "serial", "registered_at")),
    NodeSpec(label=ISSUE, key="issue_id", frame="issues", props=("issue_id", "name")),
    NodeSpec(label=ACTION, key="action_id", frame="actions",
             props=("action_id", "name", "kind", "needs_lookup", "ends_conversation")),
    NodeSpec(label=ARTICLE, key="article_id", frame="articles", props=("article_id", "topic", "family", "title")),
    NodeSpec(label=CONVERSATION, key="conversation_id", frame="conversations",
             props=("conversation_id", "started_at", "ended_at", "outcome", "handoff_required", "defeat", "turns",
                    "clarifying_questions", "repeated_actions", "quality", "csat", "repeat_contact_7d", "split")),
    NodeSpec(label=TURN, key="turn_id", frame="turns",
             props=("turn_id", "index", "reaction", "at", "propensity", "explored")),
)

RELS: tuple[RelSpec, ...] = (
    RelSpec(type="OWNS", start=CUSTOMER, end=ASSET, frame="assets", start_col="customer_id", end_col="asset_id"),
    RelSpec(type="IS_MODEL", start=ASSET, end=PRODUCT, frame="assets", start_col="asset_id", end_col="product_id"),
    RelSpec(type="RUNS_FIRMWARE", start=ASSET, end=FIRMWARE, frame="assets", start_col="asset_id",
            end_col="firmware_id"),
    RelSpec(type="FIRMWARE_OF", start=FIRMWARE, end=PRODUCT, frame="firmware", start_col="firmware_id",
            end_col="product_id"),
    RelSpec(type="STARTED", start=CUSTOMER, end=CONVERSATION, frame="conversations", start_col="customer_id",
            end_col="conversation_id"),
    RelSpec(type="ABOUT_ASSET", start=CONVERSATION, end=ASSET, frame="conversations", start_col="conversation_id",
            end_col="asset_id"),
    RelSpec(type="REPORTED", start=CONVERSATION, end=ISSUE, frame="conversations", start_col="conversation_id",
            end_col="stated_issue"),
    RelSpec(type="DETECTED_AS", start=CONVERSATION, end=ISSUE, frame="conversations", start_col="conversation_id",
            end_col="detected_issue"),
    RelSpec(type="HAS_TURN", start=CONVERSATION, end=TURN, frame="turns", start_col="conversation_id",
            end_col="turn_id"),
    RelSpec(type="NEXT", start=TURN, end=TURN, frame="turns", start_col="prev_turn_id", end_col="turn_id"),
    RelSpec(type="TOOK", start=TURN, end=ACTION, frame="turns", start_col="turn_id", end_col="action_id"),
    RelSpec(type="OFFERED", start=TURN, end=ARTICLE, frame="turns", start_col="turn_id", end_col="article_id"),
)

# ---- what the pack writes (decision 60; the frozen names, common to the pack and the lab's map) --------------------
MAP_CLUSTER_LABEL, MAP_CLUSTER_KEY = "MapCluster", "cluster_key"  # a node of the cluster tree (page 10)
REPLAY_STEP_LABEL, REPLAY_STEP_KEY = "ReplayStep", "step_key"  # one step of the learned policy's replay
NEXT_ACTION_RUN_LABEL, NEXT_ACTION_RUN_KEY = "NextActionRun", "run_id"  # the run marker, pushed last
SPLITS_INTO = "SPLITS_INTO"  # (:MapCluster)-[:SPLITS_INTO]->(:MapCluster), parent to child
HAS_MEMBER = "HAS_MEMBER"  # (:MapCluster)-[:HAS_MEMBER]->(:Conversation), from the deepest tree node holding it
HAS_REPLAY_STEP = "HAS_REPLAY_STEP"  # (:Conversation)-[:HAS_REPLAY_STEP]->(:ReplayStep), to every step, as HAS_TURN
REPLAY_NEXT = "REPLAY_NEXT"  # (:ReplayStep)-[:REPLAY_NEXT]->(:ReplayStep), between consecutive steps, as NEXT
REPLAY_CHOSE = "REPLAY_CHOSE"  # (:ReplayStep)-[:REPLAY_CHOSE]->(:Action), as TOOK
RECOMMENDED = "RECOMMENDED"  # (:Turn)-[:RECOMMENDED {next_action_rec_key, ...}]->(:Action)
RECOMMENDED_KEY = "next_action_rec_key"  # sha1(run_id | turn_id | action_id); a relationship key in the push store (decision 61)

SEED_LABEL, SEED_KEY = "NextActionSeed", "fingerprint"  # the seed loader's one marker node; its guard reads it (decision 59)

OWN_LABELS = (MAP_CLUSTER_LABEL, REPLAY_STEP_LABEL, NEXT_ACTION_RUN_LABEL)  # the only nodes the pack creates and retract deletes
WRITE_TYPES = (SPLITS_INTO, HAS_MEMBER, RECOMMENDED, HAS_REPLAY_STEP, REPLAY_NEXT, REPLAY_CHOSE)  # the relationships it writes
CUSTOMER_LABELS = tuple(n.label for n in NODES)

MAP_PREFIX = "map_"
MAP_PROPS = (  # what the map sets on a Conversation, besides the stamps `map_run_id` and `map_at`
    "map_x", "map_y", "map_cluster", "map_cluster_key", "map_leaf_key", "map_cluster_prob",
)
CONVERSATION_RESULT_PROPS = (  # what else the pack sets on a Conversation, besides `next_action_run_id` and `next_action_at`
    "next_action_logged_path", "next_action_replay_path", "next_action_replay_outcome", "next_action_embedding",
)
CLUSTER_PROPS = (  # a MapCluster's properties, besides its key and the stamps `run_id` and `created_at`
    "member_label", "level", "headline", "label", "name", "size", "map_x", "map_y", "defeat_rate", "mean_quality",
    "top_issue", "top_detected", "summary",
)
REPLAY_STEP_PROPS = ("index", "reaction")  # a ReplayStep's, besides `step_key` and the stamps
RECOMMENDED_PROPS = ("next_action_score", "next_action_rank", "next_action_model_hash")  # besides the key and the stamps
NEXT_ACTION_RUN_PROPS = (
    "run_id", "started_at", "finished_at", "seed_fingerprint", "model_hash", "route_pull", "route_push", "counts",
    "params",
)

# The payments seed's labels and types (lab/packs/fraud/generator/, lab/packs/fraud/contracts/graph.py). The pack's must not
# meet them.
PAYMENTS_NAMES = frozenset({"Account", "Device", "Email", "Address", "Phone", "TX", "Alert", "RiskCommunity", "LabRun",
                            "USES_DEVICE", "HAS_EMAIL", "HAS_ADDRESS", "ALERT_ON", "IN_RISK_COMMUNITY"})

# ---- the catalogues (page 09, "The simulator") ---------------------------------------------------------------------
IssueId = Literal["restarts", "drops_network", "no_power", "app_cant_find", "av_freeze", "setup_question",
                  "arrived_damaged", "part_missing"]
ISSUES: dict[str, str] = {
    "restarts": "Restarts on its own",
    "drops_network": "Drops off the network",
    "no_power": "Will not power on",
    "app_cant_find": "The app cannot find the device",
    "av_freeze": "Picture or audio freezes",
    "setup_question": "A setup question",
    "arrived_damaged": "Arrived damaged",
    "part_missing": "A part is missing",
}

ActionKind = Literal["ask", "lookup", "article", "procedure", "handoff", "close"]


class ActionSpec(BaseModel):
    action_id: str
    name: str
    kind: ActionKind
    needs_lookup: bool = False  # masked until look_up_device has run
    ends_conversation: bool = False
    article_topic: str | None = None  # an article action offers the article of this topic


ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec(action_id="ask_clarifying", name="Ask a clarifying question", kind="ask"),
    ActionSpec(action_id="look_up_device", name="Look up the device", kind="lookup"),
    ActionSpec(action_id="article_restart", name="Offer the restart article", kind="article", article_topic="restart"),
    ActionSpec(action_id="article_network", name="Offer the network article", kind="article", article_topic="network"),
    ActionSpec(action_id="article_pairing", name="Offer the pairing article", kind="article", article_topic="pairing"),
    ActionSpec(action_id="article_setup", name="Offer the setup article", kind="article", article_topic="setup"),
    ActionSpec(action_id="factory_reset", name="Walk through a factory reset", kind="procedure"),
    ActionSpec(action_id="firmware_update", name="Advise a firmware update", kind="procedure", needs_lookup=True),
    ActionSpec(action_id="power_check", name="Guide a power-supply check", kind="procedure"),
    ActionSpec(action_id="start_replacement", name="Start a replacement (a person approves it)", kind="handoff",
               needs_lookup=True, ends_conversation=True),
    ActionSpec(action_id="hand_off", name="Hand off to a person", kind="handoff", ends_conversation=True),
    ActionSpec(action_id="confirm_resolved", name="Confirm resolved", kind="close", ends_conversation=True),
)
ACTION_IDS: tuple[str, ...] = tuple(a.action_id for a in ACTIONS)
ACTION_BY_ID: dict[str, ActionSpec] = {a.action_id: a for a in ACTIONS}

Reaction = Literal["helped", "neutral", "unhelpful"]
Outcome = Literal["resolved", "handed_off", "asked_for_person", "abandoned"]
Split = Literal["train", "test", "holdout"]
Pattern = Literal["P1", "P2", "P3", "P4", "P5", "decoy", "none"]

PATTERNS: dict[str, str] = {
    "P1": "Firmware blind spot: restarts get the restart article and a factory reset, never a firmware check",
    "P2": "Misread issue: a picture freeze read as a network drop gets the network article",
    "P3": "Too many questions: the app cannot find the device, and three clarifying questions come first",
    "P4": "Repeat: after an article fails for a device that will not power on, the same article again",
    "P5": "A correct hand-off: damaged or missing parts go to a person early; articles first are wrong",
    "decoy": "Setup questions run long and succeed: long is not bad",
    "none": "No planted pattern",
}
