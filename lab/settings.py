"""Every setting and every judgment number, in one place.

Page 07 lists them. A builder that needs a new number adds it here and adds a row to the settings table on 07 in
the same commit. Nothing else in `lab/` reads the environment.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_PACKS = "fraud"  # what an unset, empty or blank LAB_PACKS means


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ==== The core: no use case ====================================================================================
    # The master graph
    neo4j_uri: str = Field("", alias="NEO4J_URI")  # empty: the bundled Neo4j on LAB_NEO4J_BOLT_PORT
    neo4j_username: str = Field("neo4j", alias="NEO4J_USERNAME")
    neo4j_password: str = Field("subgraph-lab", alias="NEO4J_PASSWORD")
    neo4j_database: str = Field("neo4j", alias="NEO4J_DATABASE")
    neo4j_query_uri: str | None = Field(None, alias="NEO4J_QUERY_URI")

    # Who confirms a push (decision 54): on, an agent's apply_push only asks and a person confirms. Off, for CI and
    # unattended runs, apply_push pushes.
    person_confirms: bool = Field(True, alias="LAB_PERSON_CONFIRMS")

    # The round trip's judgment numbers (page 07)
    push_batch: int = Field(5_000, alias="LAB_PUSH_BATCH")
    load_start_rows: int = Field(20_000, alias="LAB_LOAD_START_ROWS")
    key_batch: int = Field(500, alias="LAB_KEY_BATCH")

    # Packs (decision 57): the use cases on, in order. The fraud example is on by default, and an empty or blank value
    # means the default too; `LAB_PACKS=fraud,next_action` adds the next-action pack's routes and tools (page 09).
    packs: str = Field(DEFAULT_PACKS, alias="LAB_PACKS")

    # Where things live
    data_dir: Path = Field(Path("data"), alias="LAB_DATA_DIR")
    relate_bin: str = Field("relate", alias="LAB_RELATE_BIN")
    app_dist: Path = Field(Path("app/dist"), alias="LAB_APP_DIST")

    # Ports
    port: int = Field(8000, alias="LAB_PORT")
    relate_bolt_port: int = Field(7687, alias="LAB_RELATE_BOLT_PORT")
    relate_http_port: int = Field(7474, alias="LAB_RELATE_HTTP_PORT")
    relate_mcp_port: int = Field(7475, alias="LAB_RELATE_MCP_PORT")
    relate_host: str = Field("127.0.0.1", alias="LAB_RELATE_HOST")
    neo4j_bolt_port: int = Field(17687, alias="LAB_NEO4J_BOLT_PORT")
    neo4j_http_port: int = Field(17474, alias="LAB_NEO4J_HTTP_PORT")

    # ==== The fraud example (lab/packs/fraud/, pages 01 to 06) =========================================================
    # Summaries
    anthropic_api_key: str | None = Field(None, alias="ANTHROPIC_API_KEY")
    model: str = Field("claude-sonnet-5-5", alias="LAB_MODEL")

    # Judgment numbers (page 07)
    search_k: int = Field(50, alias="LAB_SEARCH_K")
    search_hops: int = Field(1, alias="LAB_SEARCH_HOPS")  # decision 41: one account-to-account step
    slice_cap: int = Field(200_000, alias="LAB_SLICE_CAP")
    summary_communities: int = Field(20, alias="LAB_SUMMARY_COMMUNITIES")
    summary_alerts: int = Field(50, alias="LAB_SUMMARY_ALERTS")
    summary_words: int = Field(120, alias="LAB_SUMMARY_WORDS")
    louvain_resolution: float = Field(1.0, alias="LAB_LOUVAIN_RESOLUTION")
    component_min: int = Field(30, alias="LAB_COMPONENT_MIN")
    weight_device: float = Field(3.0, alias="LAB_WEIGHT_DEVICE")
    weight_email: float = Field(2.0, alias="LAB_WEIGHT_EMAIL")
    weight_address: float = Field(1.5, alias="LAB_WEIGHT_ADDRESS")
    weight_payment: float = Field(1.0, alias="LAB_WEIGHT_PAYMENT")
    weight_phone: float = Field(2.0, alias="LAB_WEIGHT_PHONE")
    weight_other: float = Field(1.0, alias="LAB_WEIGHT_OTHER")
    seed: int = Field(42, alias="LAB_SEED")
    # One database for both examples: the seed loader also accepts the next-action example's seed ("next_action")
    seed_alongside: str = Field("", alias="LAB_SEED_ALONGSIDE")
    delta_sample: int = Field(1_000, alias="LAB_DELTA_SAMPLE")
    embedding_dim: int = Field(64, alias="LAB_EMBEDDING_DIM")
    shared_max: int = Field(50, alias="LAB_SHARED_MAX")
    new_account_days: int = Field(60, alias="LAB_NEW_ACCOUNT_DAYS")
    round_threshold: float = Field(10_000, alias="LAB_ROUND_THRESHOLD")
    just_under: float = Field(0.05, alias="LAB_JUST_UNDER")
    cycle_max_length: int = Field(6, alias="LAB_CYCLE_MAX_LENGTH")
    cycle_count_cap: int = Field(1000, alias="LAB_CYCLE_COUNT_CAP")
    velocity_holdout_days: int = Field(14, alias="LAB_VELOCITY_HOLDOUT_DAYS")
    velocity_min_history_days: int = Field(28, alias="LAB_VELOCITY_MIN_HISTORY_DAYS")
    velocity_min_active_days: int = Field(3, alias="LAB_VELOCITY_MIN_ACTIVE_DAYS")
    summary_small_group: int = Field(8, alias="LAB_SUMMARY_SMALL_GROUP")
    evidence_top_members: int = Field(5, alias="LAB_EVIDENCE_TOP_MEMBERS")
    evidence_max_identifiers: int = Field(10, alias="LAB_EVIDENCE_MAX_IDENTIFIERS")
    evidence_max_ids: int = Field(10, alias="LAB_EVIDENCE_MAX_IDS")
    # The TGN and LPFormer examples' size caps: over this many accounts an example builds no graph, writes no rows
    # and says why. Their times by slice size are on page 98.
    tgn_max_accounts: int = Field(2_000, alias="LAB_TGN_MAX_ACCOUNTS")
    lpformer_max_accounts: int = Field(2_000, alias="LAB_LPFORMER_MAX_ACCOUNTS")

    # The factor and policy files (page 04)
    factors_file: Path | None = Field(None, alias="LAB_FACTORS_FILE")  # None: lab/packs/fraud/factors/factors.yaml
    policy_file: Path | None = Field(None, alias="LAB_POLICY_FILE")  # None: lab/packs/fraud/factors/policy.yaml

    # ==== The next-action example (lab/packs/next_action/, page 09). Judgment numbers, every one the owner's to set; ====
    # unmeasured until a run says.
    next_action_seed: int = Field(42, alias="LAB_NEXT_ACTION_SEED")
    # One database for both examples: the seed loader also accepts the fraud example's seed and write-backs ("fraud")
    next_action_seed_alongside: str = Field("", alias="LAB_NEXT_ACTION_SEED_ALONGSIDE")
    next_action_customers: int = Field(400, alias="LAB_NEXT_ACTION_CUSTOMERS")
    next_action_conversations: int = Field(700, alias="LAB_NEXT_ACTION_CONVERSATIONS")
    next_action_days: int = Field(90, alias="LAB_NEXT_ACTION_DAYS")
    next_action_exploration: float = Field(0.12, alias="LAB_NEXT_ACTION_EXPLORATION")
    next_action_thorough_share: float = Field(0.30, alias="LAB_NEXT_ACTION_THOROUGH_SHARE")  # logged conversations a thorough agent takes
    next_action_returning_share: float = Field(0.18, alias="LAB_NEXT_ACTION_RETURNING_SHARE")  # calendar slots for a returning customer
    next_action_general_misread: float = Field(0.03, alias="LAB_NEXT_ACTION_GENERAL_MISREAD")  # other issues misread, besides P2
    next_action_misread_rate: float = Field(0.35, alias="LAB_NEXT_ACTION_MISREAD_RATE")
    next_action_survey_rate: float = Field(0.25, alias="LAB_NEXT_ACTION_SURVEY_RATE")
    next_action_patience_min: int = Field(1, alias="LAB_NEXT_ACTION_PATIENCE_MIN")
    next_action_patience_max: int = Field(4, alias="LAB_NEXT_ACTION_PATIENCE_MAX")
    next_action_max_turns: int = Field(12, alias="LAB_NEXT_ACTION_MAX_TURNS")
    next_action_repeat_days: int = Field(7, alias="LAB_NEXT_ACTION_REPEAT_DAYS")
    next_action_test_share: float = Field(0.2, alias="LAB_NEXT_ACTION_TEST_SHARE")
    next_action_holdout: int = Field(15, alias="LAB_NEXT_ACTION_HOLDOUT")
    next_action_embedding_dim: int = Field(64, alias="LAB_NEXT_ACTION_EMBEDDING_DIM")
    next_action_umap_neighbors: int = Field(15, alias="LAB_NEXT_ACTION_UMAP_NEIGHBORS")
    next_action_umap_min_dist: float = Field(0.1, alias="LAB_NEXT_ACTION_UMAP_MIN_DIST")
    next_action_umap_components: int = Field(5, alias="LAB_NEXT_ACTION_UMAP_COMPONENTS")  # what HDBSCAN clusters on; the map is 2-D
    next_action_hdbscan_min_cluster: int = Field(30, alias="LAB_NEXT_ACTION_HDBSCAN_MIN_CLUSTER")  # decision 71, chosen on data seed 7
    next_action_hdbscan_min_samples: int = Field(5, alias="LAB_NEXT_ACTION_HDBSCAN_MIN_SAMPLES")
    next_action_hdbscan_fine_min_cluster: int = Field(10, alias="LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER")  # the cluster tree's finer tier
    # The 2-D picture only (the clusters come from the 5-D reduction): its UMAP's minimum distance and spread, then the map
    # units within which conversations fan out so none share a spot. Chosen on data seed 42, page 10.
    next_action_map_min_dist_2d: float = Field(0.5, alias="LAB_NEXT_ACTION_MAP_MIN_DIST_2D")
    next_action_map_spread_2d: float = Field(1.5, alias="LAB_NEXT_ACTION_MAP_SPREAD_2D")
    next_action_map_spread_radius: float = Field(6.0, alias="LAB_NEXT_ACTION_MAP_SPREAD_RADIUS")
    next_action_hidden: int = Field(64, alias="LAB_NEXT_ACTION_HIDDEN")
    next_action_layers: int = Field(2, alias="LAB_NEXT_ACTION_LAYERS")
    next_action_epochs: int = Field(50, alias="LAB_NEXT_ACTION_EPOCHS")
    next_action_learning_rate: float = Field(0.005, alias="LAB_NEXT_ACTION_LEARNING_RATE")
    next_action_top_k: int = Field(3, alias="LAB_NEXT_ACTION_TOP_K")
    next_action_departure_price: float = Field(0.05, alias="LAB_NEXT_ACTION_DEPARTURE_PRICE")  # per nat of departing from the logged agent
    next_action_dropout: float = Field(0.3, alias="LAB_NEXT_ACTION_DROPOUT")  # on the node vectors a decision point reads, in training
    next_action_head_steps: int = Field(4, alias="LAB_NEXT_ACTION_HEAD_STEPS")  # head-only passes after each graph step
    next_action_scorecard_file: Path | None = Field(None, alias="LAB_NEXT_ACTION_SCORECARD_FILE")  # None: lab/packs/next_action/scorecard.yaml
    # The generator folder whose answer key evaluates a run from Neo4j that names none (its `--answers`): with it, a run
    # started from the app's screen or a tool replays its test and holdout conversations. None: such a run skips its
    # evaluation, and has no replay.
    next_action_answers: Path | None = Field(None, alias="LAB_NEXT_ACTION_ANSWERS")

    @field_validator("packs", mode="before")
    @classmethod
    def _blank_packs_mean_the_default(cls, value: object) -> object:
        """An empty or blank `LAB_PACKS` (a `.env` copied from an older `.env.example` holds `LAB_PACKS=`) names no pack,
        so it means the default, `fraud`, as before the fraud example became a pack."""
        if value is None or (isinstance(value, str) and not any(p.strip() for p in value.split(","))):
            return DEFAULT_PACKS
        return value

    @model_validator(mode="after")
    def _bundled_default(self) -> Settings:
        if not self.neo4j_uri:
            self.neo4j_uri = f"bolt://localhost:{self.neo4j_bolt_port}"
        return self

    @property
    def pack_names(self) -> list[str]:
        """The packs `LAB_PACKS` turns on, in the order given: `fraud` (the default, also when `LAB_PACKS` is empty or
        blank), `fraud,next_action`, or `next_action` alone, which turns the fraud example off (decision 57)."""
        return [p.strip().lower() for p in self.packs.split(",") if p.strip()]

    @property
    def query_uri(self) -> str:
        """The http(s) Query API address Relate needs (decision 25)."""
        if self.neo4j_query_uri:
            return self.neo4j_query_uri.rstrip("/")
        return derive_query_uri(self.neo4j_uri, {self.neo4j_bolt_port: self.neo4j_http_port})

    @property
    def plaintext(self) -> bool:
        """True when Relate must be told --allow-plaintext: an http:// Query API that is not loopback."""
        u = urlparse(self.query_uri)
        return u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "::1")


def derive_query_uri(bolt_uri: str, port_map: dict[int, int] | None = None) -> str:
    """neo4j+s://host -> https://host; bolt://host:7687 -> http://host:7474.

    `port_map` adds known Bolt-to-HTTP pairs, such as the bundled Neo4j's host ports. Any other port must be set
    with NEO4J_QUERY_URI.
    """
    u = urlparse(bolt_uri)
    if u.scheme in ("http", "https"):
        return bolt_uri.rstrip("/")
    secure = u.scheme.endswith("+s") or u.scheme.endswith("+ssc")
    host = u.hostname or "localhost"
    if secure:
        return f"https://{host}" + (f":{u.port}" if u.port and u.port != 7687 else "")
    port = u.port or 7687
    pairs = {7687: 7474, **(port_map or {})}
    if port in pairs:
        return f"http://{host}:{pairs[port]}"
    raise ValueError(
        f"NEO4J_URI {bolt_uri} uses Bolt port {port}; set NEO4J_QUERY_URI to the http(s) Query API address"
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    os.environ.setdefault("DO_NOT_TRACK", "1")
    return Settings()


def reload_settings() -> Settings:
    """For tests: forget the cached settings and read the environment again."""
    get_settings.cache_clear()
    return get_settings()
