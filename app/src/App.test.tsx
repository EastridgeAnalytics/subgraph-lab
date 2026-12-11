import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App, { SCREENS } from "./App";
import { api, setMock } from "./api/client";
import { mockRunIds } from "./api/mock";
import { defaultRecipe, STORAGE_KEY } from "./state/run";

beforeEach(() => window.localStorage.clear());
afterEach(() => { setMock(null); vi.restoreAllMocks(); });

const navLink = (name: string) => within(screen.getByRole("navigation", { name: "Screens" })).getByRole("link", { name });
const LOOP = ["Slice", "Run & models", "Results", "Review and push"];
const RUN_LOOP = ["Run & models", "Results", "Review and push"];

test("the nav lists the four-step loop in order, and secondary screens live in the connection popover", () => {
  setMock(true);
  render(<MemoryRouter initialEntries={["/slice"]}><App /></MemoryRouter>);
  expect(SCREENS.map((s) => s.label)).toEqual(
    ["Connect", "Slice", "Models", "Run", "Results", "Review and push", "Timeline"]);
  const links = within(screen.getByRole("navigation", { name: "Screens" })).getAllByRole("link");
  expect(links.map((l) => l.textContent)).toEqual(LOOP);
  expect(navLink("Slice")).toHaveAttribute("href", "/slice");
  expect(navLink("Run & models")).toHaveAttribute("href", "/run");
  expect(navLink("Results")).toHaveAttribute("href", "/results");
  expect(navLink("Review and push")).toHaveAttribute("href", "/review");

  // Connect, Models & factors, and Timeline are accessible from the connection popover
  const connButton = screen.getByRole("button", { name: /No run/ });
  fireEvent.click(connButton);
  const dialog = screen.getByRole("dialog", { name: "Connection and workspace tools" });
  expect(within(dialog).getByRole("link", { name: "Connect" })).toHaveAttribute("href", "/connect");
  expect(within(dialog).getByRole("link", { name: "Models & factors" })).toHaveAttribute("href", "/models");
  expect(within(dialog).getByRole("link", { name: "Timeline" })).toHaveAttribute("href", "/timeline");
});

test("with a run current, the run screens carry it, and Connect, Slice and Models do not", () => {
  setMock(true);
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ recipe: defaultRecipe(), runId: "run-7", runRecipe: null }));
  render(<MemoryRouter initialEntries={["/slice"]}><App /></MemoryRouter>);
  for (const name of RUN_LOOP) expect(navLink(name).getAttribute("href")).toMatch(/\?run=run-7$/);
  expect(navLink("Slice").getAttribute("href")).not.toContain("?");
  expect(navLink("Review and push")).toHaveAttribute("href", "/review?run=run-7");
  expect(navLink("Slice")).toHaveAttribute("aria-current", "page");

  fireEvent.click(screen.getByRole("button", { name: /run-7/ }));
  const dialog = screen.getByRole("dialog", { name: "Connection and workspace tools" });
  expect(within(dialog).getByRole("link", { name: "Timeline" })).toHaveAttribute("href", "/timeline?run=run-7");
  expect(within(dialog).getByRole("link", { name: "Connect" })).toHaveAttribute("href", "/connect");
  expect(within(dialog).getByRole("link", { name: "Models & factors" })).toHaveAttribute("href", "/models");
});

test("a shared link's run stays on screen through the menu, and the screen on show is still marked", async () => {
  setMock(true);
  const DONE = mockRunIds.done;
  render(<MemoryRouter initialEntries={[`/results?run=${DONE}`]}><App /></MemoryRouter>);
  await waitFor(() => expect(navLink("Review and push")).toHaveAttribute("href", `/review?run=${DONE}`));
  expect(navLink("Results")).toHaveAttribute("aria-current", "page");
  expect(navLink("Results")).toHaveAttribute("href", `/results?run=${DONE}`);

  fireEvent.click(navLink("Review and push"));
  expect(await screen.findByText(/^This push adds 12 alerts/)).toBeInTheDocument();
  expect(navLink("Review and push")).toHaveAttribute("aria-current", "page");
  expect(navLink("Results")).not.toHaveAttribute("aria-current");
});

test("the mock switch answers without the lab", async () => {
  setMock(true);
  expect((await api.health()).relate).toBe("1.0.1");
  await expect(api.resume("run-unknown")).rejects.toThrow(/no mock/); // a route no screen has a mock for
  setMock(null);
});

test("the nav wraps between items and never inside a label, at any width", () => {
  setMock(true);
  render(<MemoryRouter initialEntries={["/slice"]}><App /></MemoryRouter>);
  const nav = screen.getByRole("navigation", { name: "Screens" });
  expect(nav).toHaveClass("flex", "flex-wrap");
  const links = within(nav).getAllByRole("link");
  expect(links).toHaveLength(LOOP.length);
  for (const link of links) {
    expect(link).toHaveClass("whitespace-nowrap"); // a label stays on one line
  }
  expect(within(nav).getByRole("link", { name: "Review and push" })).toHaveClass("whitespace-nowrap");
  expect(within(nav).getByRole("link", { name: "Slice" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByText("subgraph-lab").closest("a")).toHaveClass("shrink-0", "whitespace-nowrap");
  expect(screen.getByRole("button", { name: "Show code" }).parentElement).toHaveClass("shrink-0", "whitespace-nowrap");
});
