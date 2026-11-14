// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ids from "../../../../tests/fixtures/phase7/search_ids.json";
import text from "../../../../tests/fixtures/phase7/search_text.json";
import { CommandPalette, SEARCH_DELAY_MS, SLOW_MS } from "./CommandPalette";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const url = { search: new URLSearchParams("cohort=c1&vs=c2&wave=2&f=age:20..30") };
vi.mock("next/navigation", () => ({ useSearchParams: () => url.search }));

// jsdom has no modal dialog and no scrolling.
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
    this.querySelector<HTMLElement>("input, button")?.focus();
  };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    if (!this.open) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
  Element.prototype.scrollIntoView = () => undefined;
});

type Call = { url: URL; signal: AbortSignal };

describe("CommandPalette", () => {
  let root: Root, host: HTMLDivElement;
  const calls: Call[] = [],
    navigate = vi.fn(),
    onClose = vi.fn();
  // What the next request answers with.
  let answer: (url: URL) => Promise<Response>;
  const json = (value: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(value), { status }));

  function Harness({ initiallyOpen = true }: { initiallyOpen?: boolean }) {
    const [open, setOpen] = useState(initiallyOpen);
    return (
      <>
        <button id="opener" onClick={() => setOpen(true)}>
          open
        </button>
        <CommandPalette
          open={open}
          onClose={() => {
            onClose();
            setOpen(false);
          }}
          navigate={navigate}
        />
      </>
    );
  }

  const dialog = () => host.querySelector("dialog")!,
    input = () => host.querySelector<HTMLInputElement>("input")!,
    options = () => [...host.querySelectorAll<HTMLElement>('[role="option"]')],
    names = () => options().map((option) => option.textContent),
    status = () => host.querySelector('[role="status"]')!.textContent,
    headings = () => [...host.querySelectorAll('[role="group"]')].map((group) => group.firstElementChild!.textContent),
    activeIndex = () => options().findIndex((option) => option.id === input().getAttribute("aria-activedescendant"));
  const wait = (ms: number) => act(async () => vi.advanceTimersByTime(ms));
  const type = (value: string) =>
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input(), value);
      input().dispatchEvent(new Event("input", { bubbles: true }));
    });
  const press = (key: string, init: KeyboardEventInit = {}, target: HTMLElement = input()) =>
    act(() => {
      target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init }));
    });
  // Types `value` and lets the debounced request answer.
  async function search(value: string) {
    type(value);
    await wait(SEARCH_DELAY_MS);
  }
  async function render(props: { initiallyOpen?: boolean } = {}) {
    await act(async () => root.render(<Harness {...props} />));
    await wait(SEARCH_DELAY_MS);
  }

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    calls.length = 0;
    navigate.mockClear();
    onClose.mockClear();
    url.search = new URLSearchParams("cohort=c1&vs=c2&wave=2&f=age:20..30");
    answer = (requested) => {
      const q = requested.searchParams.get("q") ?? "";
      if (/^\d+$/.test(q)) return json(ids);
      if (!q) return json({ q, groups: text.groups.filter((group) => ["cohort", "view"].includes(group.kind)) });
      return json(text);
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((target: string, init: RequestInit) => {
        const requested = new URL(target, "http://app");
        calls.push({ url: requested, signal: init.signal! });
        return answer(requested);
      }),
    );
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("is a labelled modal dialog around a combobox over one listbox of labelled groups", async () => {
    await render();
    expect(dialog().getAttribute("aria-label")).toBe("Search");
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(document.activeElement).toBe(input());
    expect(input().getAttribute("role")).toBe("combobox");
    expect(input().getAttribute("aria-autocomplete")).toBe("list");
    const list = host.querySelector('[role="listbox"]')!;
    expect(input().getAttribute("aria-controls")).toBe(list.id);
    expect(input().getAttribute("aria-expanded")).toBe("true");
    for (const group of host.querySelectorAll('[role="group"]')) {
      const label = document.getElementById(group.getAttribute("aria-labelledby")!)!;
      expect(label.textContent).toBeTruthy();
      expect(list.contains(group)).toBe(true);
    }
  });

  it("lists the pages, then the recent cohorts and views, for an empty query", async () => {
    await render();
    expect(headings()).toEqual(["Pages", "Cohorts", "Views"]);
    expect(names().slice(0, 3)).toEqual(["Overview", "Cohorts over time", "Attrition"]);
    expect(calls.map((call) => call.url.search)).toEqual(["?q=&limit=5"]);
    expect(status()).toBe("11 results");
  });

  it("shows each answered group, with a final Show more option where the backend has more", async () => {
    await render();
    await search("inc");
    expect(calls.at(-1)!.url.search).toBe("?q=inc&limit=5");
    expect(headings()).toEqual(["Pages", "Cohorts", "Views", "Concepts", "Variables"]);
    expect(names()).toContain("Income top decile, wave 1snapshot · W1");
    expect(names()).not.toContain("Show more concepts");
    expect(names()).toContain("Show more variables");
    expect(names()).not.toContain("Show more cohorts");
    expect(names().find((name) => name?.startsWith("bonu"))).toContain("Income from other bonuses from main job");
    // The wave ruler reads as text.
    expect(options()[names().findIndex((name) => name?.startsWith("bonu"))].querySelector('[role="img"]')!.getAttribute("aria-label")).toBe(
      "Waves: wave 1 present, wave 2 present, wave 3 present, wave 4 present",
    );
  });

  it("searches people and households by ID, with no pages", async () => {
    await render();
    await search("4018");
    expect(headings()).toEqual(["People", "Households"]);
    expect(names()[0]).toBe("Person 401800Male · born 2000 · 4 waves");
    expect(names()[5]).toBe("Show more people");
    expect(names()[6]).toBe("Household 401800Wave 4 · 3 residents");
    expect(names().at(-1)).toBe("Show more households");
  });

  it("moves through every option across groups, wrapping at both ends", async () => {
    await render();
    await search("4018");
    const last = options().length - 1;
    expect(activeIndex()).toBe(0);
    expect(options()[0].getAttribute("aria-selected")).toBe("true");
    await press("ArrowUp");
    expect(activeIndex()).toBe(last);
    await press("ArrowDown");
    expect(activeIndex()).toBe(0);
    await press("ArrowDown");
    await press("ArrowDown");
    expect(activeIndex()).toBe(2);
    expect(options().filter((option) => option.getAttribute("aria-selected") === "true")).toHaveLength(1);
    expect(document.activeElement).toBe(input());
  });

  it("makes the first option active again after each result update", async () => {
    await render();
    await press("ArrowDown");
    await press("ArrowDown");
    expect(activeIndex()).toBe(2);
    await search("4018");
    expect(activeIndex()).toBe(0);
  });

  it("opens the active option on Enter, with the URL's scope on the link", async () => {
    await render();
    await search("4018");
    await press("ArrowDown");
    await press("Enter");
    expect(navigate).toHaveBeenCalledExactlyOnceWith("/people/401801?cohort=c1&vs=c2");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("opens a cohort as the active one, keeping the comparison", async () => {
    await render();
    for (let step = 0; step < 9; step++) await press("ArrowDown"); // past the 8 pages and the first cohort
    expect(names()[activeIndex()]).toBe("Low income households" + "dynamic · W2");
    await press("Enter");
    expect(navigate).toHaveBeenCalledExactlyOnceWith("/?cohort=3f2a9c0d5e6b4a718c9d0e1f2a3b4c5d&vs=c2");
  });

  it("opens in a new tab on Ctrl/Cmd+Enter and stays open", async () => {
    const open = vi.fn();
    vi.stubGlobal("open", open);
    await render();
    await search("4018");
    await press("Enter", { ctrlKey: true });
    await press("ArrowDown");
    await press("Enter", { metaKey: true });
    expect(open.mock.calls).toEqual([
      ["/people/401800?cohort=c1&vs=c2", "_blank", "noopener"],
      ["/people/401801?cohort=c1&vs=c2", "_blank", "noopener"],
    ]);
    expect(navigate).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("makes an option active under the pointer and opens it on click", async () => {
    await render();
    await search("4018");
    const third = options()[2];
    await act(async () => third.dispatchEvent(new MouseEvent("mousemove", { bubbles: true })));
    expect(activeIndex()).toBe(2);
    await act(async () => third.click());
    expect(navigate).toHaveBeenCalledExactlyOnceWith("/people/401802?cohort=c1&vs=c2");
  });

  it("closes on Escape and returns focus to what had it before opening", async () => {
    await render({ initiallyOpen: false });
    const opener = host.querySelector<HTMLButtonElement>("#opener")!;
    opener.focus();
    await act(async () => opener.click());
    await wait(SEARCH_DELAY_MS);
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(document.activeElement).toBe(input());
    await press("Escape");
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(document.activeElement).toBe(opener);
    expect(host.querySelector("input")).toBeNull();
  });

  it("follows the browser closing the dialog itself", async () => {
    await render();
    await act(async () => {
      dialog().removeAttribute("open");
      dialog().dispatchEvent(new Event("close"));
    });
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("has the input and the Close button as its only tab stops", async () => {
    await render();
    const stops = host.querySelectorAll("dialog input, dialog button, dialog [tabindex], dialog a[href]");
    expect([...stops].map((stop) => stop.tagName + ":" + stop.textContent)).toEqual(["INPUT:", "BUTTON:Close"]);
    await act(async () => host.querySelector<HTMLButtonElement>("dialog button")!.click());
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("waits for the last keystroke and aborts the request before it", async () => {
    await render();
    calls.length = 0;
    type("in");
    await wait(SEARCH_DELAY_MS - 1);
    type("inc");
    await wait(SEARCH_DELAY_MS - 1);
    expect(calls).toHaveLength(0);
    await wait(1);
    expect(calls.map((call) => call.url.searchParams.get("q"))).toEqual(["inc"]);
    expect(calls[0].signal.aborted).toBe(false);
    type("inco");
    expect(calls[0].signal.aborted).toBe(true);
  });

  it("drops an answer that arrives after a newer keystroke", async () => {
    let release: (response: Response) => void = () => undefined;
    await render();
    answer = () => new Promise<Response>((resolve) => (release = resolve));
    await search("zzz");
    type("4018");
    await act(async () => release(new Response(JSON.stringify({ q: "zzz", groups: [] }))));
    expect(status()).toBe("");
    answer = () => json(ids);
    await wait(SEARCH_DELAY_MS);
    expect(headings()).toEqual(["People", "Households"]);
  });

  it("narrows to one kind with Show more, asking for 50, and Backspace on an empty input widens it", async () => {
    await render();
    await search("inc");
    while (names()[activeIndex()] !== "Show more variables") await press("ArrowDown");
    await press("Enter");
    await wait(SEARCH_DELAY_MS);
    expect(calls.at(-1)!.url.search).toBe("?q=inc&kinds=variable&limit=50");
    expect(input().getAttribute("aria-label")).toBe("Search variables");
    expect(host.querySelector("dialog")!.textContent).toContain("Variables");
    expect(headings()).toEqual(["Variables"]);
    expect(names().every((name) => !name?.startsWith("Show more"))).toBe(true);

    await press("Backspace"); // text left: only edits it
    expect(headings()).toEqual(["Variables"]);
    type("");
    await wait(SEARCH_DELAY_MS);
    await press("Backspace");
    await wait(SEARCH_DELAY_MS);
    expect(input().getAttribute("aria-label")).toBe("Search");
    expect(calls.at(-1)!.url.search).toBe("?q=&limit=5");
  });

  it("says when nothing matches, and announces it", async () => {
    answer = () => json({ q: "zzz", groups: [] });
    await render();
    await search("zzz");
    expect(status()).toBe("No matches for “zzz”");
    expect(options()).toHaveLength(0);
    expect(input().getAttribute("aria-expanded")).toBe("false");
    expect(input().hasAttribute("aria-activedescendant")).toBe(false);
    expect(host.querySelector('[role="listbox"]')!.hasAttribute("hidden")).toBe(true);
    expect(host.querySelector('[role="status"]')!.getAttribute("class")).not.toContain("sr-only");
  });

  it("shows the API's message when the search fails, and the pages still", async () => {
    await render();
    answer = () => json({ error: { status: 400, message: "q must be at most 100 characters." } }, 400);
    await search("overview");
    expect(status()).toBe("Search unavailable: q must be at most 100 characters.");
    expect(headings()).toEqual(["Pages"]);
  });

  it("says Searching only after 300 ms without an answer", async () => {
    await render();
    answer = () => new Promise<Response>(() => undefined);
    type("slow");
    await wait(SEARCH_DELAY_MS);
    expect(status()).toBe("");
    await wait(SLOW_MS - SEARCH_DELAY_MS - 1);
    expect(status()).toBe("");
    await wait(1);
    expect(status()).toBe("Searching…");
  });

  it("announces a count, not each keystroke", async () => {
    await render();
    type("i");
    expect(status()).toBe("");
    type("in");
    await wait(SEARCH_DELAY_MS);
    expect(status()).toMatch(/^\d+ results?$/);
  });
});
