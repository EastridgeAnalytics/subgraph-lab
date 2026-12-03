import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import App from "../App";
import { ApiError, api, setMock } from "../api/client";
import { mockCommunityKeys, mockRunIds, resetMockRuns } from "../api/mock";
import type { Recipe, RunsList } from "../api/types";
import { defaultRecipe, RunProvider, stableJson, STORAGE_KEY, useRunContext } from "../state/run";
import { listed, NEWEST, NEWEST_DONE, NONE, RECENT } from "../test/runs";
import { ConfirmDialog } from "./ConfirmDialog";
import { ProgressBar } from "./Progress";
import { NoRunNotice, useRunRef, type RunScreen } from "./RunRef";

describe("ProgressBar", () => {
  test("a fraction becomes a percentage on the bar, clamped to 0 to 100", () => {
    const { rerender } = render(<ProgressBar label="Pull" value={0.4} valueText="Running" />);
    const bar = screen.getByRole("progressbar", { name: "Pull" });
    expect(bar).toHaveAttribute("aria-valuenow", "40");
    expect(bar).toHaveAttribute("aria-valuetext", "Running");
    expect((bar.firstElementChild as HTMLElement).style.width).toBe("40%");
    rerender(<ProgressBar label="Pull" value={7} />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    rerender(<ProgressBar label="Pull" value={-1} />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "0");
  });

  test("null means working with no fraction: no value is announced", () => {
    render(<ProgressBar label="Pull" value={null} />);
    expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow");
  });
});

describe("ConfirmDialog", () => {
  function Harness({ onConfirm }: { onConfirm: () => void }) {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button type="button" onClick={() => setOpen(true)}>Ask</button>
        <ConfirmDialog open={open} title="Sure?" confirmLabel="Yes, do it" onCancel={() => setOpen(false)}
          onConfirm={() => { setOpen(false); onConfirm(); }}>
          <p>This changes things.</p>
        </ConfirmDialog>
      </>
    );
  }

  test("it shows nothing until opened, then a named alert dialog with its text and two buttons", () => {
    render(<Harness onConfirm={() => {}} />);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    const dialog = screen.getByRole("alertdialog", { name: "Sure?" });
    expect(dialog).toHaveAccessibleDescription("This changes things.");
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Yes, do it" })).toBeInTheDocument();
  });

  test("only the confirm button confirms; Cancel, Escape and the backdrop do not", () => {
    const onConfirm = vi.fn();
    const { baseElement } = render(<Harness onConfirm={onConfirm} />);
    const ask = screen.getByRole("button", { name: "Ask" });

    ask.focus(); // a real click focuses the button; fireEvent does not
    fireEvent.click(ask);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(ask).toHaveFocus(); // focus goes back to where it was

    fireEvent.click(ask);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

    fireEvent.click(ask);
    fireEvent.click(baseElement.querySelector('[aria-hidden="true"].absolute') as HTMLElement);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.click(ask);
    fireEvent.click(screen.getByRole("button", { name: "Yes, do it" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  test("Tab stays inside the dialog", () => {
    render(<Harness onConfirm={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    const confirm = screen.getByRole("button", { name: "Yes, do it" });
    confirm.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(confirm).toHaveFocus();
  });
});

describe("useRunRef", () => {
  function Show() {
    const { runId, invalid, withRun } = useRunRef();
    const { runId: current, recipeChangedSinceRun } = useRunContext();
    const { pathname, search } = useLocation();
    return (
      <>
        <p data-testid="out">{`${runId}|${invalid}|${withRun("/results")}`}</p>
        <p data-testid="context">{`${current}|${recipeChangedSinceRun}`}</p>
        <p data-testid="where">{pathname + search}</p>
      </>
    );
  }
  const at = (path: string) => render(<MemoryRouter initialEntries={[path]}><RunProvider><Show /></RunProvider></MemoryRouter>);
  const remember = (runId: string, recipe: Recipe = defaultRecipe()) => window.localStorage.setItem(STORAGE_KEY,
    JSON.stringify({ recipe, runId, runRecipe: stableJson(defaultRecipe()) }));

  beforeEach(() => window.localStorage.clear());

  test("?run= gives the run, and links keep following it", () => {
    at("/run?run=run-20261112T090000Z-ab12");
    expect(screen.getByTestId("out")).toHaveTextContent("run-20261112T090000Z-ab12|false|/results?run=run-20261112T090000Z-ab12");
  });

  test("a run in the address wins over the context's and becomes the current run, with no recipe snapshot", () => {
    remember("run-old", { ...defaultRecipe(), summaries: false }); // edited since run-old started
    expect(at("/results").getByTestId("context")).toHaveTextContent("run-old|true");
    cleanup();

    at("/results?run=run-new");
    expect(screen.getByTestId("out")).toHaveTextContent("run-new|false|/results?run=run-new");
    expect(screen.getByTestId("context")).toHaveTextContent("run-new|false"); // the edit was against run-old's recipe
    expect(JSON.parse(window.localStorage.getItem(STORAGE_KEY)!)).toMatchObject({ runId: "run-new", runRecipe: null });
  });

  test("a run from the context is written into the address, first, keeping the rest of it", () => {
    remember("run-ctx");
    at("/results?community=c1");
    expect(screen.getByTestId("where")).toHaveTextContent("/results?run=run-ctx&community=c1");
    expect(screen.getByTestId("out")).toHaveTextContent("run-ctx|false|/results?run=run-ctx");
    expect(screen.getByTestId("context")).toHaveTextContent("run-ctx|false");
  });

  test("no run and no address is no run, and not an invalid one", () => {
    at("/run");
    expect(screen.getByTestId("out")).toHaveTextContent("null|false|/results");
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/run$/);
  });

  test.each(["..", "../push", "a/b", "a b", ".hidden", "x?y=1"])("%s is refused", (bad) => {
    at(`/run?run=${encodeURIComponent(bad)}`);
    expect(screen.getByTestId("out")).toHaveTextContent("null|true|/results");
  });

});

// ---- NoRunNotice: the chooser ------------------------------------------------------------------------------------------
describe("NoRunNotice, the chooser", () => {
  function Where() {
    const { pathname, search } = useLocation();
    return <p data-testid="where">{pathname + search}</p>;
  }
  const show = (path: RunScreen, invalid = false) => render(
    <MemoryRouter initialEntries={[path]}><RunProvider><NoRunNotice screen={path} invalid={invalid} /><Where /></RunProvider></MemoryRouter>);
  const where = () => screen.getByTestId("where").textContent;
  const noticeTitled = async (title: string) => (await screen.findByText(title)).closest('[role="status"], [role="alert"]') as HTMLElement;
  const rows = () => within(screen.getByRole("list", { name: "Recent runs" })).getAllByRole("listitem");
  const startButton = () => screen.getByRole("button", { name: "Start a new run" });
  // Nothing finished: Results and Timeline have nothing to take, so they wait for a person too.
  const UNFINISHED: RunsList = { runs: RECENT.runs.filter((r) => r.status !== "done") };

  beforeEach(() => { setMock(true); window.localStorage.clear(); });
  afterEach(() => { setMock(null); vi.restoreAllMocks(); });

  test.each<[RunScreen, string]>([
    ["/results", "Choose a recent run to view its results, or start a new run."],
    ["/review", "Choose a recent run to review its push, or start a new run."],
    ["/timeline", "Choose a recent run to see its timeline, or start a new run."],
  ])("with runs in the lab and none chosen, %s says: %s", async (path, sentence) => {
    vi.spyOn(api, "runs").mockResolvedValue(UNFINISHED);
    show(path);
    const notice = await noticeTitled("No run selected");
    expect(notice).toHaveAttribute("role", "status");
    expect(notice).toHaveTextContent(sentence);
    expect(rows()).toHaveLength(UNFINISHED.runs.length);
    expect(startButton()).toBeInTheDocument();
    expect(where()).toBe(path); // nothing was picked
  });

  test("each row shows the run's id, its state and when it finished or started, and opens it on the same screen", async () => {
    vi.spyOn(api, "runs").mockResolvedValue({ runs: [
      listed("run-e", "pending", "2026-11-12T10:50:00Z"),
      listed("run-d", "running", "2026-11-12T10:40:00Z"),
      listed("run-c", "failed", "2026-11-12T10:30:00Z", "2026-11-12T10:31:10Z"),
      listed("run-b", "skipped", "2026-11-12T10:20:00Z", "2026-11-12T10:20:05Z"),
      listed("run-a", "done", "2026-11-12T10:00:00Z", "2026-11-12T10:00:45Z"),
    ] });
    show("/review");
    await noticeTitled("No run selected");
    const expected = [
      ["run-e", "Waiting", "started 2026-11-12 10:50 UTC"],
      ["run-d", "Running", "started 2026-11-12 10:40 UTC"],
      ["run-c", "Failed", "finished 2026-11-12 10:31 UTC"],
      ["run-b", "Skipped", "finished 2026-11-12 10:20 UTC"],
      ["run-a", "Finished", "finished 2026-11-12 10:00 UTC"],
    ];
    rows().forEach((row, i) => {
      const [id, state, when] = expected[i];
      expect(within(row).getByText(id, { selector: "code" })).toBeInTheDocument();
      expect(row).toHaveTextContent(state);
      expect(row).toHaveTextContent(when);
      expect(within(row).getByRole("link", { name: `Open run ${id}` })).toHaveAttribute("href", `/review?run=${id}`);
    });
  });

  test("it lists the newest 10, newest first, and says how many there are when there are more", async () => {
    const twelve = Array.from({ length: 12 }, (_, i) => listed(`run-${String(12 - i).padStart(2, "0")}`, "failed", "2026-11-12T10:00:00Z"));
    const runs = vi.spyOn(api, "runs").mockResolvedValue({ runs: twelve });
    const first = show("/results");
    await noticeTitled("No run selected");
    expect(rows()).toHaveLength(10);
    expect(rows()[0]).toHaveTextContent("run-12");
    expect(rows()[9]).toHaveTextContent("run-03");
    expect(screen.getByText("Showing the newest 10 of 12.")).toBeInTheDocument();
    expect(within(rows()[0]).getByRole("link", { name: "Open run run-12" })).toHaveAttribute("href", "/results?run=run-12");
    first.unmount();

    runs.mockResolvedValue({ runs: twelve.slice(0, 10) });
    show("/results");
    await noticeTitled("No run selected");
    expect(rows()).toHaveLength(10);
    expect(screen.queryByText(/^Showing the newest/)).not.toBeInTheDocument();
  });

  test("with no runs in the lab it says so, with no list", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(NONE);
    show("/results");
    const notice = await noticeTitled("No runs yet");
    expect(notice).toHaveTextContent("The lab has no runs yet. Pick a slice and start one.");
    expect(screen.queryByRole("list", { name: "Recent runs" })).not.toBeInTheDocument();
    expect(startButton()).toBeInTheDocument();
  });

  test("when the list does not load it says why, and Try again asks again", async () => {
    const runs = vi.spyOn(api, "runs").mockRejectedValueOnce(new Error("connection refused")).mockResolvedValue(UNFINISHED);
    show("/review");
    const notice = await noticeTitled("No run selected");
    expect(notice).toHaveTextContent("The list of runs did not load: connection refused.");
    expect(startButton()).toBeInTheDocument();
    fireEvent.click(within(notice).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(rows()).toHaveLength(UNFINISHED.runs.length));
    expect(runs).toHaveBeenCalledTimes(2);
  });

  test("a run id the lab never makes is refused at once, and the list is offered with nothing picked", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    show("/results", true);
    const notice = screen.getByRole("alert");
    expect(notice).toHaveTextContent("That is not a run id");
    expect(notice).toHaveTextContent("The run id in the address is not one the lab makes. Choose a recent run, or start a new one.");
    await waitFor(() => expect(rows()).toHaveLength(RECENT.runs.length));
    expect(startButton()).toBeInTheDocument();
    expect(where()).toBe("/results");
  });

  test.each<[string, RunScreen, () => Promise<RunsList>, boolean]>([
    ["runs to choose from", "/review", async () => RECENT, false],
    ["no runs", "/results", async () => NONE, false],
    ["a list that did not load", "/results", async () => { throw new Error("connection refused"); }, false],
    ["a refused id", "/results", async () => RECENT, true],
  ])("Start a new run goes to Slice, with %s", async (_, path, answer, invalid) => {
    vi.spyOn(api, "runs").mockImplementation(answer);
    show(path, invalid);
    fireEvent.click(await screen.findByRole("button", { name: "Start a new run" }));
    expect(where()).toBe("/slice");
  });
});

// ---- which run a screen shows (decision 55) -------------------------------------------------------------------------
describe("which run a screen shows", () => {
  function Where() {
    const { pathname, search } = useLocation();
    return <p data-testid="where">{pathname + search}</p>;
  }
  const mount = (path: string) => render(<MemoryRouter initialEntries={[path]}><App /><Where /></MemoryRouter>);
  const where = () => screen.getByTestId("where").textContent;
  const stored = () => (JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "{}") as { runId?: string | null }).runId ?? null;
  // Something only the screen with a run on it shows, once it has loaded.
  const READY: Record<string, () => Promise<HTMLElement>> = {
    "/run": () => screen.findByRole("list", { name: "Steps" }),
    "/results": () => screen.findByRole("table", { name: "Accounts and their risk scores" }),
    "/timeline": () => screen.findByRole("slider", { name: "As of" }),
  };

  beforeEach(() => { setMock(true); window.localStorage.clear(); resetMockRuns(); });
  afterEach(() => { setMock(null); vi.restoreAllMocks(); });

  test.each<[string, string, string]>([
    ["/results", NEWEST_DONE, "the newest finished run"],
    ["/timeline", NEWEST_DONE, "the newest finished run"],
    ["/run", NEWEST, "the newest run, still going"],
  ])("with no run chosen, %s opens %s: %s", async (path, id) => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    mount(path);
    await READY[path]();
    expect(where()).toBe(`${path}?run=${id}`);
    await waitFor(() => expect(stored()).toBe(id)); // it becomes the current run
  });

  test("a picked run goes into the address beside what was there, so ?mock=1 and an open community are kept", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    const ring = mockCommunityKeys.ring;
    mount(`/results?mock=1&community=${ring}`);
    expect(await screen.findByRole("heading", { level: 2, name: `Community ${ring}` })).toBeInTheDocument();
    expect(where()).toBe(`/results?run=${NEWEST_DONE}&mock=1&community=${ring}`);
    expect(await screen.findByText("Showing the newest finished run")).toBeInTheDocument(); // still the app's pick
  });

  test("Review and push never takes a run from the list: it shows the list, since a push is only on a run a person chose", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    const review = vi.spyOn(api, "review");
    mount("/review");
    expect(await screen.findByText("No run selected")).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Recent runs" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(RECENT.runs.length);
    expect(where()).toBe("/review");
    expect(review).not.toHaveBeenCalled();
    expect(stored()).toBeNull();

    fireEvent.click(within(list).getByRole("link", { name: `Open run ${mockRunIds.done}` }));
    expect(await screen.findByText(/^This push adds 12 alerts/)).toBeInTheDocument(); // the person's pick
    expect(review).toHaveBeenCalledWith(mockRunIds.done);
  });

  test("the run this browser last used comes before the lab's list", async () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ recipe: defaultRecipe(), runId: mockRunIds.done, runRecipe: null }));
    const runs = vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    mount("/results");
    await READY["/results"]();
    await waitFor(() => expect(where()).toBe(`/results?run=${mockRunIds.done}`));
    expect(runs).not.toHaveBeenCalled();
  });

  // ---- when the app picked the run -------------------------------------------------------------------------------
  const pickedNotice = () => (screen.queryByText(/^Showing the newest/)?.closest('[role="status"]') ?? null) as HTMLElement | null;

  test.each<[string, string, string]>([
    ["/results", "Showing the newest finished run", `so this is run ${NEWEST_DONE}, finished 2026-11-12 09:21 UTC.`],
    ["/timeline", "Showing the newest finished run", `so this is run ${NEWEST_DONE}, finished 2026-11-12 09:21 UTC.`],
    ["/run", "Showing the newest run", `so this is run ${NEWEST}, started 2026-11-12 09:40 UTC.`],
  ])("when the app picked the run, %s says so at the top: %s", async (path, title, body) => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    mount(path);
    await READY[path]();
    const notice = (await screen.findByText(title)).closest('[role="status"]') as HTMLElement;
    expect(notice).toHaveTextContent(`No run was selected in this browser, ${body}`);
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.compareDocumentPosition(notice) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByText(/^Showing the newest/)).toHaveLength(1);
  });

  test("Choose another run opens the recent runs in place, and opening one shows it as an ordinary choice", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    mount("/results");
    await READY["/results"]();
    const choose = await screen.findByRole("button", { name: "Choose another run" });
    expect(choose).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("list", { name: "Recent runs" })).not.toBeInTheDocument();
    fireEvent.click(choose);
    expect(choose).toHaveAttribute("aria-expanded", "true");
    const list = screen.getByRole("list", { name: "Recent runs" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(RECENT.runs.length);

    fireEvent.click(within(list).getByRole("link", { name: `Open run ${mockRunIds.done}` }));
    await waitFor(() => expect(where()).toBe(`/results?run=${mockRunIds.done}`));
    await READY["/results"]();
    expect(pickedNotice()).toBeNull();
    await waitFor(() => expect(stored()).toBe(mockRunIds.done));
  });

  test("the same run opened from a link, from this browser's last run, or after a reload shows no notice", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    const at = (entry: string | { pathname: string; search: string; state: unknown }) =>
      render(<MemoryRouter initialEntries={[entry]}><App /></MemoryRouter>);

    at(`/results?run=${NEWEST_DONE}`); // a copied link: no router state
    await READY["/results"]();
    expect(pickedNotice()).toBeNull();
    await waitFor(() => expect(stored()).toBe(NEWEST_DONE));
    cleanup();

    at("/results"); // this browser's last run, which the link above made current
    await READY["/results"]();
    expect(pickedNotice()).toBeNull();
    cleanup();

    // A reload: history keeps the router state of the entry, from an earlier page load.
    at({ pathname: "/results", search: `?run=${NEWEST_DONE}`, state: { picked: "an-earlier-page-load" } });
    await READY["/results"]();
    expect(pickedNotice()).toBeNull();
  });

  test("Show code shows the code of a run opened from a link, not the run this browser used before", async () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
      recipe: { ...defaultRecipe(), summaries: false }, runId: "run-stale", runRecipe: stableJson(defaultRecipe()),
    })); // run-stale, and a recipe edited since it started
    const code = vi.spyOn(api, "code");
    mount(`/results?run=${mockRunIds.done}`);
    await READY["/results"]();
    fireEvent.click(screen.getByRole("button", { name: "Show code" }));
    const dialog = screen.getByRole("dialog");
    await waitFor(() => expect(code).toHaveBeenCalledWith(mockRunIds.done));
    expect(code).not.toHaveBeenCalledWith("run-stale");
    expect(within(dialog).getByText(mockRunIds.done)).toBeInTheDocument();
    expect(within(dialog).queryByText(/The recipe has changed since/)).not.toBeInTheDocument();
  });

  test("an id that is not a run id is never replaced by one from the list", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    mount("/results?run=..%2Fetc");
    expect(await screen.findByText("That is not a run id")).toBeInTheDocument();
    expect(await screen.findByRole("list", { name: "Recent runs" })).toBeInTheDocument(); // the list is in
    await act(async () => {});
    expect(where()).toBe("/results?run=..%2Fetc");
    expect(stored()).toBeNull();
  });

  // ---- a run the lab does not have -----------------------------------------------------------------------------------
  const GONE = "run-20261101T080000Z-gone01";
  const notFound = () => Promise.reject(new ApiError(404, `no run ${GONE}`));
  const GONE_TEXT = "This lab does not hold that run. Its runs may have been cleared, or the link came from another lab. " +
    "Choose a recent run, or start a new one.";

  test.each<[string, () => void]>([
    ["/run", () => { vi.spyOn(api, "run").mockImplementation(notFound); }],
    ["/results", () => { vi.spyOn(api, "accounts").mockImplementation(notFound); vi.spyOn(api, "communities").mockImplementation(notFound); }],
    ["/review", () => { vi.spyOn(api, "review").mockImplementation(notFound); }],
    ["/timeline", () => { vi.spyOn(api, "timeline").mockImplementation(notFound); }],
  ])("%s, on a run the lab does not have, says so once with the list, and forgets the run", async (path, answer404) => {
    answer404();
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ recipe: defaultRecipe(), runId: GONE, runRecipe: null }));
    mount(path);
    const title = await screen.findByText(`The lab has no run ${GONE}`);
    expect(title.closest('[role="alert"]')).toHaveTextContent(GONE_TEXT);
    expect(await screen.findByRole("list", { name: "Recent runs" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start a new run" })).toBeInTheDocument();
    await act(async () => {}); // let every load come back: Results asks for two lists
    expect(screen.getAllByText(`The lab has no run ${GONE}`)).toHaveLength(1);
    expect(screen.queryByText(/did not load|did not answer/)).not.toBeInTheDocument(); // in place of the load error

    await waitFor(() => expect(stored()).toBeNull()); // forgotten, so the menu no longer carries it
    expect(within(screen.getByRole("navigation", { name: "Screens" })).getByRole("link", { name: "Results" })).toHaveAttribute("href", "/results");
    expect(where()).toBe(`${path}?run=${GONE}`); // the address is left as it was
  });

  test("a run the lab does not have, opened from a link, is not brought back by its address once forgotten", async () => {
    const run = vi.spyOn(api, "run").mockImplementation(notFound);
    mount(`/run?run=${GONE}`);
    await screen.findByText(`The lab has no run ${GONE}`);
    await waitFor(() => expect(stored()).toBeNull());
    await act(async () => {});
    expect(stored()).toBeNull();
    expect(run).toHaveBeenCalledTimes(1);
  });

  test("a failure that is not a 404 is still the screen's own load error", async () => {
    vi.spyOn(api, "review").mockRejectedValue(new ApiError(500, "the review could not be built"));
    mount(`/review?run=${mockRunIds.done}`);
    expect(await screen.findByText("The review did not load")).toBeInTheDocument();
    expect(screen.queryByText(/^The lab has no run/)).not.toBeInTheDocument();
    expect(stored()).toBe(mockRunIds.done);
  });
});
