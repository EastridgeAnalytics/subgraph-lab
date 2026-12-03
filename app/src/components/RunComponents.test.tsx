import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import App from "../App";
import { api, setMock } from "../api/client";
import { mockRunIds, resetMockRuns } from "../api/mock";
import type { Recipe } from "../api/types";
import { defaultRecipe, RunProvider, stableJson, STORAGE_KEY, useRunContext } from "../state/run";
import { NEWEST, NEWEST_DONE, RECENT } from "../test/runs";
import { ConfirmDialog } from "./ConfirmDialog";
import { ProgressBar } from "./Progress";
import { NoRunNotice, useRunRef } from "./RunRef";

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

describe("useRunRef and NoRunNotice", () => {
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

  test("the notice differs for a missing run and a refused one, and both point to Slice", () => {
    const { rerender } = render(<MemoryRouter><NoRunNotice screen="/review" invalid={false} /></MemoryRouter>);
    expect(screen.getByText("No run yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Slice" })).toHaveAttribute("href", "/slice");
    rerender(<MemoryRouter><NoRunNotice screen="/results" invalid /></MemoryRouter>);
    expect(screen.getByText("That is not a run id")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Slice" })).toHaveAttribute("href", "/slice");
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

  test("Review and push never takes a run from the list: a push is only on a run a person chose", async () => {
    vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    const review = vi.spyOn(api, "review");
    mount("/review");
    expect(await screen.findByText("No run yet")).toBeInTheDocument();
    expect(where()).toBe("/review");
    expect(review).not.toHaveBeenCalled();
    expect(stored()).toBeNull();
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
    const runs = vi.spyOn(api, "runs").mockResolvedValue(RECENT);
    mount("/results?run=..%2Fetc");
    expect(await screen.findByText("That is not a run id")).toBeInTheDocument();
    await act(async () => {}); // let anything the screen asked for come back
    expect(where()).toBe("/results?run=..%2Fetc");
    expect(runs).not.toHaveBeenCalled();
  });
});
