import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { api, setMock, setMockNextAction } from "../api/client";
import { enrichMockRunIds } from "../api/mockEnrichment";
import { enrichPushSentence } from "./Enrichment";

beforeEach(() => { setMock(true); setMockNextAction(true); window.localStorage.clear(); });
afterEach(() => { setMock(null); setMockNextAction(null); vi.restoreAllMocks(); });

const RUN = enrichMockRunIds.done;
const mountStep = (step: "slice" | "run" | "results" | "review", run: string | null = RUN) =>
  render(<MemoryRouter initialEntries={[run ? `/enrichment?run=${run}&step=${step}` : `/enrichment?step=${step}`]}><App /></MemoryRouter>);

test("General enrichment tab appears before Next action and Fraud detection and opens Slice", async () => {
  mountStep("slice");
  expect(await screen.findByRole("heading", { level: 1, name: "General enrichment" })).toBeInTheDocument();
  const switcher = screen.getByRole("group", { name: "Example graph" });
  await within(switcher).findByRole("button", { name: "Next action" });
  expect(within(switcher).getAllByRole("button").map((b) => b.textContent)).toEqual(["General enrichment", "Next action", "Fraud detection"]);
  expect(within(switcher).getByRole("button", { name: "General enrichment" })).toHaveAttribute("aria-pressed", "true");
});

test("Slice supports Cypher and vector/text search modes, algorithm selection, prefix validation, and Estimate before Run", async () => {
  const estSpy = vi.spyOn(api, "enrichSliceEstimate");
  const startSpy = vi.spyOn(api, "enrichStart");
  mountStep("slice");
  expect(await screen.findByRole("heading", { level: 1, name: "General enrichment" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Inspect completed run/i })).not.toBeInTheDocument();

  const runBtn = screen.getByRole("button", { name: "Run enrichment" });
  expect(runBtn).toBeDisabled();

  // Toggle PageRank off then back on
  const prBtn = screen.getByRole("button", { name: /PageRank/ });
  expect(prBtn).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(prBtn);
  expect(prBtn).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(prBtn);
  expect(prBtn).toHaveAttribute("aria-pressed", "true");

  // Estimate in Cypher mode
  fireEvent.click(screen.getByRole("button", { name: "Estimate" }));
  const panel = await screen.findByRole("region", { name: "Estimate" });
  expect(within(panel).getByText("148")).toBeInTheDocument();
  expect(within(panel).getByText("312")).toBeInTheDocument();
  expect(runBtn).toBeEnabled();
  expect(estSpy).toHaveBeenCalledWith(expect.objectContaining({ mode: "cypher" }));

  // Switch to vector/text search mode drops estimate and re-disables Run
  fireEvent.click(screen.getByRole("tab", { name: "By vector / text search" }));
  expect(screen.getByRole("button", { name: "Run enrichment" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Estimate" }));
  expect(await screen.findByRole("region", { name: "Estimate" })).toHaveTextContent("94");
  expect(estSpy).toHaveBeenLastCalledWith(expect.objectContaining({ mode: "search" }));

  // Select optional numeric edge weight property (discovered from schema/estimate)
  const weightSelect = screen.getByLabelText("Edge weight property (PageRank & Louvain)");
  expect(weightSelect).toHaveValue("");
  fireEvent.change(weightSelect, { target: { value: "amount" } });
  expect(weightSelect).toHaveValue("amount");

  // Run starts enrichment with weight_property and navigates to step=run
  fireEvent.click(screen.getByRole("button", { name: "Run enrichment" }));
  await waitFor(() => expect(startSpy).toHaveBeenCalledTimes(1));
  expect(startSpy).toHaveBeenCalledWith(expect.objectContaining({ weight_property: "amount" }));
  expect(await screen.findByRole("list", { name: "Enrichment steps" })).toBeInTheDocument();
});

test("Results shows the midnight subgraph preview with Bridgr upgrade ribbon, communities, and enriched node table", async () => {
  mountStep("results");
  expect(await screen.findByRole("img", { name: /Enriched subgraph/ })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "www.bridgr-platform.com" })).toHaveAttribute("href", "https://www.bridgr-platform.com");
  const table = screen.getByRole("table", { name: "Enriched nodes and GDS properties" });
  expect(within(table).getByText("A0001287")).toBeInTheDocument();
  expect(within(table).getAllByText(/ring: ring_1/).length).toBeGreaterThan(0);
  expect(within(table).getByText("0.08420")).toBeInTheDocument();

  // Filter by Community #1
  fireEvent.click(screen.getByRole("button", { name: /Community #1/ }));
  expect(within(table).getByText("A0001723")).toBeInTheDocument();
  expect(within(table).queryByText("A0001287")).not.toBeInTheDocument();
});

test("Review and push enforces two-click confirmation with Cancel focused and sends confirm true only on confirm", async () => {
  const pushSpy = vi.spyOn(api, "enrichPush");
  mountStep("review");
  expect(await screen.findByRole("table", { name: "What the push would write" })).toBeInTheDocument();
  expect(screen.getByText(/This push updates 148 nodes across 2 labels with gds_\* properties, and deletes nothing\./)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Push to the master graph" }));
  const dialog = screen.getByRole("alertdialog");
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
  expect(dialog).toHaveTextContent("Nothing is deleted");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(pushSpy).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Push to the master graph" }));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm and push" }));
  expect(await screen.findByText("Pushed to the master graph")).toBeInTheDocument();
  expect(pushSpy).toHaveBeenCalledWith(RUN, true);
});

test("enrichPushSentence formats singular and plural counts cleanly", () => {
  expect(enrichPushSentence([{ entity: "Account", kind: "node", total: 1, created: 0, updated: 1, skipped: 0, batches: 1, landed: false }], "gds_"))
    .toBe("This push updates 1 node across 1 label with gds_* properties, and deletes nothing.");
});

test("opening /enrichment?step=slice without ?run= fetches runs once and does not loop", async () => {
  const runsSpy = vi.spyOn(api, "enrichRuns");
  mountStep("slice", null);
  expect(await screen.findByRole("heading", { level: 1, name: "General enrichment" })).toBeInTheDocument();
  await new Promise((r) => setTimeout(r, 300));
  expect(runsSpy).toHaveBeenCalledTimes(1);
});
