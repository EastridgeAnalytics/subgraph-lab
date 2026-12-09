import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { api, setMock, setMockNextAction } from "../api/client";
import { mockNaPoints, mockNaTree, naMockRunIds } from "../api/mockNextAction";
import type { RunManifest } from "../api/types";
import { CHECK_CYPHER } from "../components/NaCheck";
import { layoutPoints, pointInCluster, WENT_BADLY } from "../components/NaMap";
import { nodeName } from "../components/NaTree";
import { defaultConversation, PURPOSE, pushSentence, READING_GUIDE, STEP_ORDER } from "./NextAction";

beforeEach(() => { setMock(true); setMockNextAction(true); window.localStorage.clear(); });
afterEach(() => { setMock(null); setMockNextAction(null); vi.restoreAllMocks(); });

const RUN = naMockRunIds.newest;
const mount = (url = `/next-action?run=${RUN}`) => render(<MemoryRouter initialEntries={[url]}><App /></MemoryRouter>);
const dots = (container: HTMLElement) => Array.from(container.querySelectorAll<SVGCircleElement>("circle[data-conversation]"));
// The map, the tree and the last card's numbers come after the run, its points and its tree have loaded: under a full
// parallel run that can take longer than the 1 s default, so these waits allow 8 s (as the conversation panel's do).
const SLOW = { timeout: 8000 };
const mapFor = () => screen.findByRole("img", { name: /^Map of \d+ conversations/ }, SLOW);
const stepItems = async () => within(await screen.findByRole("list", { name: "Steps" }, SLOW)).getAllByRole("listitem");
const stepNamed = (items: HTMLElement[], name: string) => items.find((li) => li.getAttribute("data-step") === name)!;
const fmt = (n: number) => n.toLocaleString("en-US");

test("the page opens with what it is, and a short list of how to read it, always shown", async () => {
  mount();
  expect(await screen.findByRole("heading", { name: "Next action" })).toBeInTheDocument();
  expect(screen.getByText(PURPOSE)).toBeInTheDocument();
  expect(PURPOSE).toBe("A worked example on made-up data: help-desk conversations between a support agent and customers about " +
    "their devices. The lab maps them so you can see which kinds go badly, learns which action the agent should take next, and " +
    "replays the conversations it never saw to show the path it would take. Nothing is written to Neo4j until a person confirms.");
  const how = screen.getByRole("region", { name: "How to read this page" });
  const items = within(how).getAllByRole("listitem");
  expect(items.map((li) => li.textContent)).toEqual(READING_GUIDE.map(([name, text]) => `${name}: ${text}`));
  expect(items[0]).toHaveTextContent("The run: each step the lab took, from pulling the conversations out of Neo4j to the dry run of the push.");
  expect(items[5]).toHaveTextContent("Check it in Neo4j: after the push, the same tree, map and paths in Bloom or Neo4j Browser.");
});

test("it shows the run's steps in the order they run, each with a plain title and status; the push waits for a person", async () => {
  mount();
  const steps = await stepItems();
  expect(steps.map((s) => s.getAttribute("data-step"))).toEqual([...STEP_ORDER]);
  expect(steps[0]).toHaveTextContent("Pull the conversations out of Neo4j");
  expect(steps[1]).toHaveTextContent("Read each turn");
  expect(steps[2]).toHaveTextContent("Learn a vector for each node");
  expect(steps[3]).toHaveTextContent("Map the conversations");
  expect(steps[4]).toHaveTextContent("Keep training apart");
  expect(steps[5]).toHaveTextContent("Learn the next action");
  expect(steps[6]).toHaveTextContent("Replay the conversations it never saw");
  expect(steps[7]).toHaveTextContent("Rank the top three at each turn");
  expect(steps[8]).toHaveTextContent("Stage the write-back");
  expect(steps[9]).toHaveTextContent("Dry run");
  expect(steps[10]).toHaveTextContent("Push to Neo4j");
  for (const s of steps.slice(0, 10)) expect(s).toHaveTextContent("Done");
  expect(steps[10]).toHaveTextContent("Waiting");
  expect(steps[10]).toHaveTextContent("Waiting for a person to confirm, below.");
  expect(screen.getByText(/10 of 11 steps done/)).toBeInTheDocument();
});

test("each step's plain line is built from its counts", async () => {
  const m = await api.naRun(RUN);
  const c = (step: string) => m.steps.find((s) => s.name === step)!.counts;
  mount();
  const steps = await stepItems();
  const line = (name: string) => stepNamed(steps, name).querySelector("p")!.textContent;
  expect(line("pull")).toBe(`Copied the conversations, their turns, customers and devices into a Relate file for this run: ` +
    `${fmt(c("pull").nodes)} nodes, ${fmt(c("pull").relationships)} relationships.`);
  expect(line("frames")).toBe("Turned the graph into tables: for each turn, the conversation so far and what the agent did next.");
  expect(line("embed")).toBe("Node2Vec walked the graph and gave every node a list of numbers that reflects what it is connected to.");
  expect(line("map")).toBe(`Gave each conversation one vector, grouped alike ones into ${c("map").clusters} clusters ` +
    `(${c("map").tree_nodes} groups with the smaller ones), and placed them on a flat map.`);
  expect(line("dataset")).toBe(`Built the training graph from the ${c("dataset").conversations} training conversations only, so the ` +
    "model never sees the ones it is tested on.");
  expect(line("train")).toBe(`Trained a graph neural network to pick the agent's next action at ${fmt(c("train").decision_points)} ` +
    "turns, and a simpler model without the graph to compare with.");
  expect(line("evaluate")).toBe(`Played the model's choices forward in the simulator on ${c("evaluate").test} test and ` +
    `${c("evaluate").holdout} held-out conversations.`);
  expect(line("recommend")).toBe(`Ranked the model's top three actions at each of the ${fmt(c("recommend").turns)} turns in those conversations.`);
  expect(line("stage")).toBe("Put everything to write back into the run's push file: the map, the tree, the replays and the recommendations.");
  expect(line("review")).toBe(`Checked what the push would write against Neo4j, without writing anything: ${fmt(c("review").rows)} rows.`);
});

test("a step's raw counts and note sit under a closed Details toggle", async () => {
  const m = await api.naRun(RUN);
  mount();
  const steps = await stepItems();
  const train = stepNamed(steps, "train");
  const details = train.querySelector("details")!;
  expect(details).not.toHaveAttribute("open");
  expect(within(train).getByText("Details")).toBeInTheDocument();
  expect(details).toHaveTextContent(`Mlp milliseconds ${fmt(m.steps.find((s) => s.name === "train")!.counts.mlp_milliseconds)}`);
  expect(details).toHaveTextContent(/^Details.*Epochs 40.*loss per epoch: 0\.\d{4}/);
  expect(stepNamed(steps, "map").querySelector("details")).toHaveTextContent("Tree nodes");
  expect(stepNamed(steps, "map").querySelector("details")).toHaveTextContent("vector of");
  expect(stepNamed(steps, "stage").querySelector("details")).toHaveTextContent("Conversation map");
  // the push has no counts and no note yet, so nothing to open
  expect(stepNamed(steps, "push").querySelector("details")).toBeNull();
  fireEvent.click(within(train).getByText("Details"));
  expect(details).toHaveAttribute("open");
});

test("steps the run's spec did not ask for are not shown; a skipped step says why; a missing count leaves its clause out", async () => {
  const done = await api.naRun(RUN);
  const byName = (s: RunManifest["steps"][number]) => {
    if (s.name === "embed" || s.name === "map") return { ...s, status: "pending" as const, counts: {}, started_at: null, finished_at: null };
    if (s.name === "evaluate") return { ...s, status: "skipped" as const, counts: {}, note: "no answer key: the run's spec names no generator folder" };
    if (s.name === "pull") return { ...s, counts: { nodes: 12 } };
    if (s.name === "train") return { ...s, counts: {} };
    return s;
  };
  vi.spyOn(api, "naRun").mockResolvedValue({ ...done, steps: done.steps.map(byName) });
  mount();
  const steps = await stepItems();
  const names = steps.map((s) => s.getAttribute("data-step"));
  expect(names).not.toContain("embed");
  expect(names).not.toContain("map");
  expect(names).toHaveLength(9);
  expect(screen.getByText(/7 of 9 steps done/)).toBeInTheDocument();
  const evaluate = stepNamed(steps, "evaluate");
  expect(evaluate).toHaveTextContent("Skipped");
  expect(evaluate).toHaveTextContent("no answer key: the run's spec names no generator folder");
  expect(evaluate).not.toHaveTextContent("Played the model's choices forward");
  expect(stepNamed(steps, "pull").querySelector("p")).toHaveTextContent(/for this run: 12 nodes\.$/);
  expect(stepNamed(steps, "train").querySelector("p"))
    .toHaveTextContent(/^Trained a graph neural network to pick the agent's next action, and a simpler model without the graph to compare with\.$/);
});

test("with no ?run= it takes the newest run", async () => {
  mount("/next-action");
  await waitFor(() => expect(screen.getByRole("combobox", { name: "Run" })).toHaveValue(RUN));
  expect(await screen.findByText(/10 of 11 steps done/)).toHaveTextContent(`Run ${RUN}`);
});

test("the map has one mark per conversation, red for went badly and grey for the rest; the legend says what went badly means", async () => {
  mount();
  const svg = await mapFor();
  const marks = dots(svg.parentElement!);
  expect(marks).toHaveLength(mockNaPoints.length);
  const defeats = mockNaPoints.filter((p) => p.defeat).length;
  expect(marks.filter((m) => m.getAttribute("data-defeat") === "true")).toHaveLength(defeats);
  expect(new Set(marks.map((m) => m.getAttribute("fill")))).toEqual(new Set(["#dc2626", "#94a3b8"]));
  const legend = within(screen.getByRole("list", { name: "Legend" })).getAllByRole("listitem");
  expect(WENT_BADLY).toBe("Went badly: the customer asked for a person, or the agent handed off when the help desk's own rules did not require it.");
  expect(legend.map((li) => li.textContent)).toEqual([WENT_BADLY, "Did not go badly"]);
  expect(svg).toHaveAccessibleName(`Map of ${mockNaPoints.length} conversations, each a dot; red dots went badly`);
  const card = screen.getByRole("region", { name: "The map" });
  expect(card).toHaveTextContent("One dot per conversation. Dots that sit close together went the same way: a similar problem, a " +
    "similar device, similar actions. The axes have no units; only closeness matters. Red dots went badly. Pick a cluster below to light it up here.");
  // "Defeat" is gone from the screen's own words (the server's cluster summaries are data, and keep theirs)
  expect(screen.getByRole("region", { name: "The clusters" })).toHaveTextContent("Went badly");
  expect(screen.queryByText(/^Defeat/)).toBeNull();
});

test("the cards say what they show in plain words", async () => {
  mount();
  await screen.findByRole("list", { name: "Cluster tree" }, SLOW);
  expect(screen.getByRole("region", { name: "The clusters" })).toHaveTextContent("The groups the map found, worst first: how many " +
    "conversations, the share that went badly, and the most common issue. Open a cluster to see the smaller groups inside it. " +
    "Pick a row to light it up on the map.");
  expect(screen.getByRole("region", { name: "One conversation" })).toHaveTextContent("Only test and held-out conversations, which " +
    "the model never learned from. Left: what the agent did, turn by turn, and how the customer reacted; under each turn, the " +
    "model's top three picks for that moment (TOP PICK is its first choice). Right: the path the model would take from the same " +
    "start, played out in the simulator. The simulator is made up, so this shows how the model behaves, not how good it is.");
  expect(screen.getByRole("region", { name: "Review and push" })).toHaveTextContent("The dry run: what the push would write to " +
    "Neo4j. Each conversation gets its place on the map, its cluster and both paths; new nodes hold the cluster tree and the " +
    "replayed steps; new relationships link them. Nothing is sent until you confirm, and the whole run can be taken back out by its id.");
});

test("the map's table lists every conversation behind its disclosure", async () => {
  mount();
  await mapFor();
  fireEvent.click(screen.getByText("View as table"));
  expect(await screen.findByRole("table", { name: "The conversations on the map" })).toBeInTheDocument();
  expect(screen.getByText(new RegExp(`of ${mockNaPoints.length} conversations`))).toBeInTheDocument();
});

test("hovering a dot shows what the customer said, how it ended and the cluster", async () => {
  mount();
  const svg = await mapFor();
  const mark = dots(svg.parentElement!).find((m) => m.getAttribute("data-conversation") === "conv-0006")!;
  fireEvent.mouseEnter(mark);
  const tip = await screen.findByRole("tooltip");
  expect(tip).toHaveTextContent("conv-0006");
  expect(tip).toHaveTextContent("Customer said:");
  expect(tip).toHaveTextContent("Ended: Asked for a person");
  expect(tip).toHaveTextContent("Cluster:");
  fireEvent.mouseLeave(mark);
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
});

test("dots on almost the same spot are fanned out, with defeat at the centre", () => {
  const base = { cluster: 0, cluster_key: "c0", fine_cluster_key: null, issue: "x", split: "train" as const, turns: 2, quality: 50 };
  const same = [
    { ...base, conversation_id: "a", x: 0, y: 0, outcome: "resolved" as const, defeat: false },
    { ...base, conversation_id: "b", x: 0.2, y: 0.1, outcome: "resolved" as const, defeat: false },
    { ...base, conversation_id: "c", x: 0.1, y: 0.2, outcome: "handed_off" as const, defeat: true },
    { ...base, conversation_id: "far", x: 1000, y: 1000, outcome: "resolved" as const, defeat: false },
  ];
  const placed = layoutPoints(same);
  const at = (id: string) => placed.find((p) => p.point.conversation_id === id)!;
  expect(placed).toHaveLength(4);
  const centre = at("c");
  for (const id of ["a", "b"]) expect(Math.hypot(at(id).x - centre.x, at(id).y - centre.y)).toBeGreaterThan(3);
  expect(Math.hypot(at("a").x - at("b").x, at("a").y - at("b").y)).toBeGreaterThan(3);
  expect(Math.hypot(at("far").x - centre.x, at("far").y - centre.y)).toBeGreaterThan(100);
  expect(layoutPoints(same)).toEqual(placed); // deterministic
  expect(layoutPoints([])).toEqual([]);
});

test("the tree lists the root, the headline clusters and the finer ones, worst defeat rate first within a level", async () => {
  mount();
  const tree = await screen.findByRole("list", { name: "Cluster tree" }, SLOW);
  expect(within(tree).getByRole("button", { name: "All conversations" })).toBeInTheDocument();
  const heads = mockNaTree.filter((n) => n.level === 1).sort((a, b) => b.defeat_rate - a.defeat_rate);
  const shown = Array.from(tree.querySelectorAll("li[data-level='1']")).map((li) => li.getAttribute("data-cluster"));
  expect(shown).toHaveLength(heads.length);
  expect(shown.slice(0, 2)).toEqual(heads.slice(0, 2).map((h) => h.cluster_key));
  expect(tree.querySelector("li[data-level='2']")).toBeNull();
  const withKids = mockNaTree.find((n) => n.level === 1 && mockNaTree.some((c) => c.parent_key === n.cluster_key))!;
  fireEvent.click(within(tree).getByRole("button", { name: `Expand Cluster ${withKids.label}` }));
  expect(tree.querySelectorAll(`li[data-cluster='${withKids.cluster_key}'] li[data-level='2']`).length).toBeGreaterThan(0);
  expect(within(tree).getByText(withKids.summary)).toBeInTheDocument();
  // The finer clusters show their short names, never their keys.
  const finer = mockNaTree.filter((n) => n.parent_key === withKids.cluster_key);
  for (const f of finer) {
    expect(f.name).toMatch(new RegExp(`^Cluster ${withKids.label}\\.[1-9]\\d*$`));
    expect(within(tree).getByRole("button", { name: f.name })).toBeInTheDocument();
  }
  expect(within(tree).queryByText(new RegExp(finer[0].cluster_key))).toBeNull();
});

test("a tree row's name is the server's, and the root reads All conversations", () => {
  const [root, head] = [mockNaTree[0], mockNaTree.find((n) => n.level === 1)!];
  expect(root.name).toBe("All");
  expect(nodeName(root)).toBe("All conversations");
  expect(nodeName(head)).toBe(`Cluster ${head.label}`);
  expect(nodeName({ ...head, level: 2, name: "Noise cluster 1" })).toBe("Noise cluster 1");
});

test("picking a headline cluster lights up its dots and fades the rest; picking it again clears", async () => {
  mount();
  const svg = await mapFor();
  const tree = await screen.findByRole("list", { name: "Cluster tree" }, SLOW);
  const head = mockNaTree.filter((n) => n.level === 1)[0];
  const members = mockNaPoints.filter((p) => pointInCluster(p, head)).length;
  expect(members).toBeGreaterThan(0);
  expect(members).toBeLessThan(mockNaPoints.length);
  fireEvent.click(within(tree).getByRole("button", { name: `Cluster ${head.label}` }));
  const marks = dots(svg.parentElement!);
  expect(marks.filter((m) => m.getAttribute("data-state") === "highlighted")).toHaveLength(members);
  expect(marks.filter((m) => m.getAttribute("data-state") === "faded")).toHaveLength(mockNaPoints.length - members);
  fireEvent.click(within(tree).getByRole("button", { name: `Cluster ${head.label}` }));
  expect(dots(svg.parentElement!).every((m) => m.getAttribute("data-state") === "all")).toBe(true);
});

test("the conversation panel opens on a held-out conversation the agent lost and the replay did not", async () => {
  mount();
  const logged = await screen.findByRole("region", { name: "What the agent did" }, { timeout: 8000 });
  const replay = screen.getByRole("region", { name: "What the model would do" });
  const picker = screen.getByRole("combobox", { name: "Conversation" });
  expect(picker).toHaveValue("conv-0006");
  expect(picker).toHaveDisplayValue(/held out/);

  const turns = within(logged).getAllByRole("listitem").filter((li) => li.hasAttribute("data-turn"));
  expect(turns).toHaveLength(4);
  const chips = within(turns[0]).getAllByRole("listitem");
  expect(chips).toHaveLength(3);
  expect(chips[0]).toHaveAttribute("data-top", "true");
  expect(chips[0]).toHaveTextContent("Top pick");
  expect(chips[1]).toHaveAttribute("data-top", "false");
  expect(within(logged).getAllByText("Top pick")).toHaveLength(4);
  expect(within(turns[0]).getByText("Neutral")).toBeInTheDocument();

  expect(within(replay).getAllByRole("listitem").filter((li) => li.hasAttribute("data-step")).length).toBeGreaterThan(1);
  expect(logged.querySelector("[data-outcome]")).toHaveTextContent("Asked for a person");
  expect(replay.querySelector("[data-outcome]")).toHaveTextContent("Resolved");
  expect(logged).toHaveTextContent("Quality 22");
});

test("a conversation with no replay says so", async () => {
  const trainOnly = mockNaPoints.find((p) => p.split === "train")!;
  vi.spyOn(api, "naConversations").mockImplementation(async (id, split) => ({
    run_id: id,
    conversations: split === "test"
      ? [{ conversation_id: trainOnly.conversation_id, issue: trainOnly.issue, outcome: trainOnly.outcome, defeat: trainOnly.defeat,
          cluster: trainOnly.cluster, replay_outcome: null, replay_defeat: null }]
      : [],
  }));
  mount();
  expect(await screen.findByText("No replay for this conversation.", {}, { timeout: 8000 })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "What the model would do" })).not.toHaveTextContent("Ended:");
  expect(screen.getByRole("region", { name: "What the agent did" })).toHaveTextContent("The model made no picks for this conversation");
});

test("the default conversation is a held-out loss the replay won, else a held-out one, else the first", () => {
  const row = (id: string, split: "test" | "holdout", defeat: boolean, replay_defeat: boolean | null) =>
    ({ conversation_id: id, issue: "", outcome: "", defeat, cluster: 0, replay_outcome: null, replay_defeat, split });
  expect(defaultConversation([row("t", "test", true, false), row("h1", "holdout", false, false), row("h2", "holdout", true, false)])?.conversation_id).toBe("h2");
  expect(defaultConversation([row("t", "test", true, false), row("h1", "holdout", true, true)])?.conversation_id).toBe("h1");
  expect(defaultConversation([row("t", "test", true, false)])?.conversation_id).toBe("t");
  expect(defaultConversation([])).toBeNull();
});

test("the review shows the plan as a table and says in a sentence what will be written", async () => {
  mount();
  const table = await screen.findByRole("table", { name: "What the push would write" });
  for (const name of ["Conversation", "MapCluster", "ReplayStep", "NextActionRun", "(MapCluster)-[:SPLITS_INTO]->(MapCluster)",
    "(MapCluster)-[:HAS_MEMBER]->(Conversation)", "(Turn)-[:RECOMMENDED]->(Action)", "(Conversation)-[:HAS_REPLAY_STEP]->(ReplayStep)",
    "(ReplayStep)-[:REPLAY_NEXT]->(ReplayStep)", "(ReplayStep)-[:REPLAY_CHOSE]->(Action)"]) {
    expect(within(table).getByText(name)).toBeInTheDocument();
  }
  for (const h of ["Rows planned", "Created", "Updated"]) expect(within(table).getByRole("columnheader", { name: h })).toBeInTheDocument();
  expect(screen.getByText(/^This push writes \d+ nodes and [\d,]+ relationships to the master graph/)).toHaveTextContent("and deletes nothing.");
});

test("the push sentence counts from the plan", () => {
  const e = (kind: string, total: number, created = total, updated = 0) =>
    ({ entity: "x", kind, total, created, updated, skipped: 0, batches: 1, landed: false });
  expect(pushSentence([e("node", 1), e("relationship", 1, 0, 1)]))
    .toBe("This push writes 1 node and 1 relationship to the master graph (1 new, 1 updated) and deletes nothing.");
});

test("pushing asks first, says what is written, and sends confirm true only on the confirm", async () => {
  const push = vi.spyOn(api, "naPush");
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Push to the master graph" }));
  const dialog = screen.getByRole("alertdialog");
  expect(dialog).toHaveTextContent("It writes these nodes: NextActionRun, Conversation, MapCluster, ReplayStep.");
  expect(dialog).toHaveTextContent("Nothing is deleted");
  expect(push).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(push).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Push to the master graph" }));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm and push" }));
  expect(await screen.findByText("Pushed to the master graph")).toBeInTheDocument();
  expect(push).toHaveBeenCalledTimes(1);
  expect(push).toHaveBeenCalledWith(RUN, true);
  expect(screen.getByRole("table", { name: "What landed" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Push to the master graph" })).not.toBeInTheDocument();
});

test("a push that fails says so and deletes nothing", async () => {
  vi.spyOn(api, "naPush").mockRejectedValue(new Error("The master graph said no."));
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Push to the master graph" }));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm and push" }));
  expect(await screen.findByText("The push request failed")).toBeInTheDocument();
  expect(screen.getByText("The master graph said no.")).toBeInTheDocument();
});

test("when nodes are missing on the master graph the push button is disabled and the screen says why", async () => {
  vi.spyOn(api, "naReview").mockImplementation(async (id) => ({
    run_id: id, plan: [{ entity: "Conversation", kind: "node", total: 3, created: 3, updated: 0, skipped: 0, batches: 1, landed: false }],
    plan_text: "", staged: {}, missing_on_master: { Action: 4, Device: 0 }, push_requested_at: null,
  }));
  mount();
  expect(await screen.findByRole("button", { name: "Push to the master graph" })).toBeDisabled();
  expect(screen.getByText("Some nodes are not on the master graph")).toBeInTheDocument();
  expect(screen.getByText(/Action \(4\)/)).not.toHaveTextContent("Device");
});

test("with no runs it says so and offers to start one; the start button starts a run", async () => {
  // any 200 turns the example on, so the menu probe and the screen both see an empty list
  vi.spyOn(api, "naRuns").mockResolvedValue({ runs: [] });
  const start = vi.spyOn(api, "naStart");
  mount("/next-action");
  expect(await screen.findByText("No runs yet")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "How to read this page" })).toBeInTheDocument(); // always shown
  expect(screen.queryByRole("region", { name: "Check it in Neo4j" })).not.toBeInTheDocument(); // no run, nothing to check
  expect(screen.queryByRole("list", { name: "Steps" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Start a run" }));
  await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
  expect(await screen.findByRole("list", { name: "Steps" })).toBeInTheDocument();
});

test("the run selector asks for the list again when the run on screen finishes, and then reads finished", async () => {
  const done = await api.naRun(RUN);
  const listed = await api.naRuns();
  let finished = false; // the server's truth: the run finishes between the screen's first and second poll
  let polls = 0;
  vi.spyOn(api, "naRun").mockImplementation(async () => {
    polls += 1;
    if (polls >= 2) finished = true;
    return finished ? done : {
      ...done, status: "running" as const, finished_at: null,
      steps: done.steps.map((s) => (s.name === "review" ? { ...s, status: "running" as const, finished_at: null } : s)),
    };
  });
  const asked = vi.spyOn(api, "naRuns").mockImplementation(async () => ({
    runs: listed.runs.map((r) => (r.run_id === RUN && !finished ? { ...r, status: "running" as const, finished_at: null } : r)),
  }));
  mount();
  const selected = async () => (await screen.findByRole("combobox", { name: "Run" }) as HTMLSelectElement).selectedOptions[0];
  expect((await selected()).textContent).toMatch(new RegExp(`^${RUN} · running · started `));
  await waitFor(() => expect(polls).toBeGreaterThanOrEqual(2), { timeout: 4000 });
  await waitFor(async () => expect((await selected()).textContent).toMatch(new RegExp(`^${RUN} · finished · finished `)), SLOW);
  const after = asked.mock.calls.length;
  await new Promise((r) => setTimeout(r, 1500)); // no more polls once done, and no reload loop
  expect(asked.mock.calls.length).toBe(after);
});

test("a route that fails shows that panel's error with a way to try again, and the other panels still load", async () => {
  vi.spyOn(api, "naMapPoints").mockRejectedValue(new Error("The map is not ready."));
  mount();
  expect(await screen.findByText("The map did not load")).toBeInTheDocument();
  expect(screen.getByText("The map is not ready.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  expect(await screen.findByRole("list", { name: "Cluster tree" }, SLOW)).toBeInTheDocument();
  expect(await screen.findByRole("table", { name: "What the push would write" })).toBeInTheDocument();
});

test("the other panels have error states too", async () => {
  vi.spyOn(api, "naMapTree").mockRejectedValue(new Error("no tree"));
  vi.spyOn(api, "naConversations").mockRejectedValue(new Error("no conversations"));
  vi.spyOn(api, "naReview").mockRejectedValue(new Error("no review"));
  mount();
  expect(await screen.findByText("The cluster tree did not load")).toBeInTheDocument();
  expect(await screen.findByText("The conversations did not load")).toBeInTheDocument();
  expect(await screen.findByText("The review did not load")).toBeInTheDocument();
});

// ---- Check it in Neo4j ---------------------------------------------------------------------------------------------------------
const checkCard = () => screen.findByRole("region", { name: "Check it in Neo4j" }, SLOW);
const check = (card: HTMLElement, name: string) => within(card).getByRole("group", { name });

test("the last card says where and how to check the run in Neo4j, with this run's numbers from the mock", async () => {
  const m = await api.naRun(RUN);
  const stage = m.steps.find((s) => s.name === "stage")!.counts;
  const headlines = mockNaTree.filter((n) => n.level === 1)
    .sort((a, b) => b.defeat_rate - a.defeat_rate || b.size - a.size || (a.cluster_key < b.cluster_key ? -1 : 1));
  const finer = mockNaTree.filter((n) => n.level === 2).length;
  mount();
  const card = await checkCard();
  expect(card).toHaveTextContent("After you push, check the results in Neo4j:");
  expect(card).not.toHaveTextContent("This run is in Neo4j");
  expect(card).toHaveTextContent("In Bloom (Explore in the Aura console, or Neo4j Desktop) or Neo4j Browser.");
  expect(card).toHaveTextContent("MapCluster by name, Conversation by conversation_id, Action by name, ReplayStep by index, Turn by reaction.");
  // the order: the four phrases, then the counts, then how to take the run back out
  const groups = within(card).getAllByRole("group").map((g) => g.querySelector("h3")!.textContent);
  expect(groups).toEqual(['"cluster tree"', '"cluster $name"', '"the map"', '"conversation $id"', "The counts"]);

  await waitFor(() => expect(check(card, '"cluster tree"')).toHaveTextContent(`Choose the hierarchical layout. One node, All, with ` +
    `${headlines.length} clusters under it and ${finer} smaller groups under those: the same tree as The clusters above.`), SLOW);
  const worst = headlines[0];
  expect(check(card, '"cluster $name"')).toHaveTextContent(`Try ${worst.name} (the worst cluster above). Bloom should show ` +
    `${worst.size} conversations, the same as its row.`);
  // the worst cluster named here is the first headline row of The clusters
  const tree = screen.getByRole("list", { name: "Cluster tree" });
  expect(tree.querySelector("li[data-level='1'] button[aria-pressed]")).toHaveTextContent(worst.name);
  expect(check(card, '"the map"')).toHaveTextContent("Select all, then Layout, Coordinate layout, x map_x, y map_y. The picture " +
    "should match The map above, the same way up.");
  await waitFor(() => expect(check(card, '"conversation $id"')).toHaveTextContent("Try conv-0006 (the conversation open above). " +
    "Its logged turns should match the left column and its replayed steps the right."), SLOW);
  expect(check(card, "The counts")).toHaveTextContent(`In Neo4j Browser, one query totals what the newest run wrote. Expect ` +
    `${stage.cluster} clusters, ${stage.replay_step} replayed steps, ${stage.recommendation} recommendations and ` +
    `${stage.conversation_map} conversations mapped.`);
  // the counts it expects are the dry run's rows too
  const plan = within(await screen.findByRole("table", { name: "What the push would write" }, SLOW));
  expect(plan.getByText("MapCluster").closest("tr")).toHaveTextContent(String(stage.cluster));
  expect(card).toHaveTextContent(`To take the run back out: python -m lab.packs.next_action retract ${RUN} --confirm.`);
});

test("the conversation the card names follows the one picked above", async () => {
  mount();
  const picker = await screen.findByRole("combobox", { name: "Conversation" }, SLOW);
  const other = Array.from(picker.querySelectorAll("option")).map((o) => o.value).find((v) => v !== "conv-0006")!;
  fireEvent.change(picker, { target: { value: other } });
  const card = await checkCard();
  await waitFor(() => expect(check(card, '"conversation $id"')).toHaveTextContent(`Try ${other} (the conversation open above).`), SLOW);
});

test("after the push the card says the run is in Neo4j, and the push step reads done with the rows it wrote", async () => {
  mount();
  expect(await checkCard()).toHaveTextContent("After you push, check the results in Neo4j:");
  fireEvent.click(await screen.findByRole("button", { name: "Push to the master graph" }, SLOW));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm and push" }));
  expect(await screen.findByText("Pushed to the master graph", {}, SLOW)).toBeInTheDocument();
  const card = await checkCard();
  await waitFor(() => expect(card).toHaveTextContent("This run is in Neo4j. Check it:"), SLOW);
  expect(card).not.toHaveTextContent("After you push");
  const rows = (await api.naReview(RUN)).plan.reduce((n, e) => n + e.total, 0);
  const push = stepNamed(await stepItems(), "push");
  expect(push).toHaveTextContent("Done");
  expect(push).toHaveTextContent(`Wrote ${fmt(rows)} rows back to Neo4j after a person confirmed.`);
  expect(screen.getByText(/11 of 11 steps done/)).toBeInTheDocument();
});

test("a run whose manifest says pushed opens the card on 'This run is in Neo4j'", async () => {
  const done = await api.naRun(RUN);
  vi.spyOn(api, "naRun").mockResolvedValue({
    ...done, steps: done.steps.map((s) => (s.name === "push" ? { ...s, status: "done" as const, counts: { rows: 4568 } } : s)),
  });
  mount();
  expect(await checkCard()).toHaveTextContent("This run is in Neo4j. Check it:");
  expect(stepNamed(await stepItems(), "push")).toHaveTextContent("Wrote 4,568 rows back to Neo4j after a person confirmed.");
});

test("each query has a copy button that copies it and says Copied", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  mount();
  const card = await checkCard();
  const tree = check(card, '"cluster tree"');
  expect(within(tree).getByLabelText('Cypher for "cluster tree"')).toHaveTextContent(CHECK_CYPHER.tree.replace(/\n/g, " "));
  fireEvent.click(within(tree).getByRole("button", { name: 'Copy "cluster tree"' }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(CHECK_CYPHER.tree));
  expect(await within(tree).findByRole("button", { name: 'Copied "cluster tree"' })).toBeInTheDocument();
  fireEvent.click(within(check(card, "The counts")).getByRole("button", { name: "Copy The counts" }));
  await waitFor(() => expect(writeText).toHaveBeenLastCalledWith(CHECK_CYPHER.counts));
});

test("a copy the browser refuses says to select the text instead", async () => {
  Object.defineProperty(navigator, "clipboard", { value: { writeText: vi.fn().mockRejectedValue(new Error("no")) }, configurable: true });
  mount();
  const map = check(await checkCard(), '"the map"');
  fireEvent.click(within(map).getByRole("button", { name: 'Copy "the map"' }));
  expect(await within(map).findByText("Could not copy. Select the text and copy it.")).toBeInTheDocument();
});

test("every query on the card is in demo/next-action/README.md word for word", async () => {
  // The tests run in Node, so the guide is read from the repo itself (the app has no Node types: the modules are typed here).
  const [fsName, urlName, pathName] = ["node:fs", "node:url", "node:path"];
  const fs = (await import(/* @vite-ignore */ fsName)) as { readFileSync: (path: string, encoding: "utf-8") => string };
  const url = (await import(/* @vite-ignore */ urlName)) as { fileURLToPath: (href: string) => string };
  const path = (await import(/* @vite-ignore */ pathName)) as { resolve: (...parts: string[]) => string; dirname: (p: string) => string };
  const here = path.dirname(url.fileURLToPath(import.meta.url)); // app/src/screens
  const text = fs.readFileSync(path.resolve(here, "../../../demo/next-action/README.md"), "utf-8").replace(/\r\n/g, "\n");
  for (const [name, cypher] of Object.entries(CHECK_CYPHER)) {
    expect(text.includes(`\`\`\`cypher\n${cypher}\n\`\`\``), name).toBe(true);
  }
  expect(Object.keys(CHECK_CYPHER)).toHaveLength(5);
  // and the guide's words for the screen's parts are the screen's
  expect(text).toContain('"Went badly" has one meaning throughout: the customer asked for a person, or the agent handed off when the help desk\'s\nown rules did not require it.');
  expect(text).toContain("`MapCluster` by `name`,\n   `Conversation` by `conversation_id`, `Action` by `name`, `ReplayStep` by `index`, `Turn` by `reaction`.");
});

test("a run that is still going shows its steps and waits for the steps the panels need", async () => {
  const done = await api.naRun(RUN);
  vi.spyOn(api, "naRun").mockResolvedValue({
    ...done, status: "running",
    steps: done.steps.map((s, i) => (i < 2 ? s : { ...s, status: i === 2 ? "running" : "pending", counts: {} })),
  });
  mount();
  expect(await screen.findByRole("list", { name: "Steps" })).toBeInTheDocument();
  expect(await screen.findAllByText(/^Waiting for the step that makes/)).toHaveLength(4);
  expect(screen.queryByRole("img", { name: /^Map of/ })).not.toBeInTheDocument();
});
