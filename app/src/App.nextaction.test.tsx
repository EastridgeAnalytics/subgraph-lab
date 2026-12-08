import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App, { SCREENS } from "./App";
import { api, setMock, setMockNextAction } from "./api/client";
import { naMockRunIds } from "./api/mockNextAction";
import { NA_STORAGE_KEY } from "./state/naRun";

beforeEach(() => window.localStorage.clear());
afterEach(() => { setMock(null); setMockNextAction(null); vi.restoreAllMocks(); });

const nav = () => within(screen.getByRole("navigation", { name: "Screens" }));

test("with the example off (the default), the nav has the seven screens and no Next action", async () => {
  setMock(true);
  const probe = vi.spyOn(api, "naRuns");
  render(<MemoryRouter initialEntries={["/connect"]}><App /></MemoryRouter>);
  await waitFor(() => expect(probe).toHaveBeenCalled());
  await expect(probe.mock.results[0].value).rejects.toMatchObject({ status: 404 });
  expect(nav().getAllByRole("link").map((l) => l.textContent)).toEqual(SCREENS.map((s) => s.label));
  expect(nav().queryByRole("link", { name: "Next action" })).not.toBeInTheDocument();
});

test("with the example off, /next-action shows nothing, like any unknown path", async () => {
  setMock(true);
  render(<MemoryRouter initialEntries={["/next-action"]}><App /></MemoryRouter>);
  await waitFor(() => expect(screen.queryByText("Loading…")).not.toBeInTheDocument());
  expect(screen.queryByRole("heading", { name: "Next action" })).not.toBeInTheDocument();
});

test("with the example on, Next action is the eighth item, after Timeline, and links to /next-action", async () => {
  setMock(true);
  setMockNextAction(true);
  render(<MemoryRouter initialEntries={["/connect"]}><App /></MemoryRouter>);
  const link = await screen.findByRole("link", { name: "Next action" });
  expect(link).toHaveAttribute("href", "/next-action");
  const labels = nav().getAllByRole("link").map((l) => l.textContent);
  expect(labels).toHaveLength(8);
  expect(labels[7]).toBe("Next action");
  expect(labels[6]).toBe("Timeline");
});

test("the link carries the run the Next action screen is on, and not the other examples' run", async () => {
  setMock(true);
  setMockNextAction(true);
  window.localStorage.setItem(NA_STORAGE_KEY, naMockRunIds.older);
  render(<MemoryRouter initialEntries={["/connect"]}><App /></MemoryRouter>);
  const link = await screen.findByRole("link", { name: "Next action" });
  expect(link).toHaveAttribute("href", `/next-action?run=${naMockRunIds.older}`);
  expect(nav().getByRole("link", { name: "Connect" })).toHaveAttribute("href", "/connect");
});

test("opening the screen makes its run the one the menu carries, and the screen is marked as current", async () => {
  setMock(true);
  setMockNextAction(true);
  render(<MemoryRouter initialEntries={["/next-action"]}><App /></MemoryRouter>);
  await waitFor(() => expect(nav().getByRole("link", { name: "Next action" })).toHaveAttribute("href", `/next-action?run=${naMockRunIds.newest}`));
  expect(nav().getByRole("link", { name: "Next action" })).toHaveAttribute("aria-current", "page");
});
