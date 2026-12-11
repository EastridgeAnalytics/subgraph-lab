import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "./App";
import { api, setMock, setMockNextAction } from "./api/client";
import { naMockRunIds } from "./api/mockNextAction";
import { NA_STORAGE_KEY } from "./state/naRun";

beforeEach(() => window.localStorage.clear());
afterEach(() => { setMock(null); setMockNextAction(null); vi.restoreAllMocks(); });

const nav = () => within(screen.getByRole("navigation", { name: "Screens" }));
const LOOP = ["Slice", "Run & models", "Results", "Review and push"];

test("with the example off (the default), the switcher offers General enrichment and Fraud detection without Next action", async () => {
  setMock(true);
  const probe = vi.spyOn(api, "naRuns");
  render(<MemoryRouter initialEntries={["/slice"]}><App /></MemoryRouter>);
  await waitFor(() => expect(probe).toHaveBeenCalled());
  await expect(probe.mock.results[0].value).rejects.toMatchObject({ status: 404 });
  expect(nav().getAllByRole("link").map((l) => l.textContent)).toEqual(LOOP);
  const switcher = screen.getByRole("group", { name: "Example graph" });
  expect(within(switcher).getAllByRole("button").map((b) => b.textContent)).toEqual(["General enrichment", "Fraud detection"]);
});

test("with the example off, /next-action shows nothing, like any unknown path", async () => {
  setMock(true);
  render(<MemoryRouter initialEntries={["/next-action"]}><App /></MemoryRouter>);
  await waitFor(() => expect(screen.queryByText("Loading...")).not.toBeInTheDocument());
  expect(screen.queryByRole("heading", { name: /Next action/i })).not.toBeInTheDocument();
});

test("with the example on, the graph switcher lists General enrichment first, then Next action and Fraud detection", async () => {
  setMock(true);
  setMockNextAction(true);
  render(<MemoryRouter initialEntries={["/slice"]}><App /></MemoryRouter>);
  const switcher = await screen.findByRole("group", { name: "Example graph" });
  const naBtn = await within(switcher).findByRole("button", { name: "Next action" });
  expect(within(switcher).getAllByRole("button").map((b) => b.textContent)).toEqual(["General enrichment", "Next action", "Fraud detection"]);
  const fraudBtn = within(switcher).getByRole("button", { name: "Fraud detection" });
  expect(fraudBtn).toHaveAttribute("aria-pressed", "true");
  expect(naBtn).toHaveAttribute("aria-pressed", "false");

  fireEvent.click(naBtn);
  await waitFor(() => expect(naBtn).toHaveAttribute("aria-pressed", "true"));
  expect(nav().getAllByRole("link").map((l) => l.textContent)).toEqual(LOOP);
  expect(nav().getByRole("link", { name: "Slice" })).toHaveAttribute("aria-current", "page");
});

test("switching to Next action carries the stored Next action run, and not the other example's run", async () => {
  setMock(true);
  setMockNextAction(true);
  window.localStorage.setItem(NA_STORAGE_KEY, naMockRunIds.older);
  render(<MemoryRouter initialEntries={["/slice"]}><App /></MemoryRouter>);
  const switcher = await screen.findByRole("group", { name: "Example graph" });
  fireEvent.click(within(switcher).getByRole("button", { name: "Next action" }));
  await waitFor(() => expect(nav().getByRole("link", { name: "Results" }))
    .toHaveAttribute("href", `/next-action?run=${naMockRunIds.older}&step=results`));
  expect(nav().getByRole("link", { name: "Review and push" }))
    .toHaveAttribute("href", `/next-action?run=${naMockRunIds.older}&step=review`);
});

test("opening /next-action makes its newest run the one the step links carry, and marks the current step", async () => {
  setMock(true);
  setMockNextAction(true);
  render(<MemoryRouter initialEntries={["/next-action?step=results"]}><App /></MemoryRouter>);
  await waitFor(() => expect(nav().getByRole("link", { name: "Results" }))
    .toHaveAttribute("href", `/next-action?run=${naMockRunIds.newest}&step=results`));
  expect(nav().getByRole("link", { name: "Results" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("button", { name: "Next action" })).toHaveAttribute("aria-pressed", "true");
});
