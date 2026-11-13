// @vitest-environment jsdom
import { act, useState, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  Disclosure,
  EmptyState,
  ErrorState,
  NavigationPending,
  ProgressBar,
  SegmentedControl,
  Sheet,
  Skeleton,
  Stat,
  StatRow,
  Tabs,
  WaveSwitcher,
} from "./index";

// next/link needs the App Router outside Next; a plain anchor keeps the DOM.
vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: { href: string; children: ReactNode } & Record<string, unknown>) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

let container: HTMLDivElement, root: Root;
beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  document.body.innerHTML = "";
});

const render = (node: ReactNode) => act(() => root.render(node));
const press = (key: string, init: KeyboardEventInit = {}) =>
  act(() => {
    (document.activeElement ?? document.body).dispatchEvent(
      new KeyboardEvent("keydown", { key, bubbles: true, ...init }),
    );
  });
const active = () => document.activeElement as HTMLElement;

describe("Tabs", () => {
  it("renders links in a labelled nav with aria-current on the current tab", () => {
    render(
      <Tabs
        label="Domains"
        items={[
          { label: "Education", href: "/people/1?d=education", current: false },
          { label: "Work", href: "/people/1?d=work", current: true },
          { label: "Finances", href: "/people/1?d=finances", current: false },
        ]}
      />,
    );
    const nav = container.querySelector("nav")!;
    expect(nav.getAttribute("aria-label")).toBe("Domains");
    const links = Array.from(nav.querySelectorAll("a"));
    expect(links).toHaveLength(3);
    expect(links.map((a) => a.getAttribute("aria-current"))).toEqual([
      null,
      "page",
      null,
    ]);
  });

  it("keeps every tab in the keyboard order", () => {
    render(
      <Tabs
        label="Views"
        items={[
          { label: "Flows", href: "?v=flows", current: true },
          { label: "Matrix", href: "?v=matrix", current: false },
        ]}
      />,
    );
    for (const link of Array.from(container.querySelectorAll("a"))) {
      expect(link.hasAttribute("tabindex")).toBe(false);
      act(() => link.focus());
      expect(active()).toBe(link);
    }
  });
});

describe("SegmentedControl", () => {
  function Controlled({ onChange }: { onChange?: (v: string) => void }) {
    const [value, setValue] = useState("all");
    return (
      <SegmentedControl
        name="residency"
        label="Residents"
        value={value}
        onChange={(next) => {
          setValue(next);
          onChange?.(next);
        }}
        options={[
          { value: "all", label: "Everyone", count: 12000 },
          { value: "resident", label: "Residents" },
          { value: "away", label: "Away" },
        ]}
      />
    );
  }
  const radios = () =>
    Array.from(container.querySelectorAll<HTMLElement>('[role="radio"]'));

  it("is a radio group with only the selected option in the Tab order", () => {
    render(<Controlled />);
    expect(container.querySelector('[role="radiogroup"]')?.getAttribute("aria-label")).toBe(
      "Residents",
    );
    expect(radios().map((r) => r.getAttribute("aria-checked"))).toEqual([
      "true",
      "false",
      "false",
    ]);
    expect(radios().map((r) => r.tabIndex)).toEqual([0, -1, -1]);
    expect(radios()[0].textContent).toContain("12 000");
  });

  it("moves focus and selection with the arrow keys, Home and End", () => {
    const onChange = vi.fn();
    render(<Controlled onChange={onChange} />);
    act(() => radios()[0].focus());
    press("ArrowRight");
    expect(active()).toBe(radios()[1]);
    expect(radios()[1].getAttribute("aria-checked")).toBe("true");
    expect(radios()[1].tabIndex).toBe(0);
    press("ArrowDown");
    expect(active()).toBe(radios()[2]);
    press("ArrowRight"); // wraps
    expect(active()).toBe(radios()[0]);
    press("ArrowLeft"); // wraps back
    expect(active()).toBe(radios()[2]);
    press("Home");
    expect(active()).toBe(radios()[0]);
    press("End");
    expect(active()).toBe(radios()[2]);
    expect(onChange.mock.calls.map(([v]) => v)).toEqual([
      "resident",
      "away",
      "all",
      "away",
      "all",
      "away",
    ]);
    expect(
      (container.querySelector('input[type="hidden"]') as HTMLInputElement).value,
    ).toBe("away");
  });

  it("with links, the arrows move focus without navigating", () => {
    render(
      <WaveSwitcher
        wave={2}
        hrefFor={(w) => `/?wave=${w}`}
        counts={{ 1: 31141, 2: 35216, 3: 42736, 4: 52764 }}
      />,
    );
    const links = Array.from(container.querySelectorAll("a"));
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/?wave=1",
      "/?wave=2",
      "/?wave=3",
      "/?wave=4",
    ]);
    expect(links.map((a) => a.getAttribute("aria-current"))).toEqual([
      null,
      "true",
      null,
      null,
    ]);
    expect(links.map((a) => a.tabIndex)).toEqual([-1, 0, -1, -1]);
    expect(container.querySelector('[role="group"]')?.getAttribute("aria-label")).toBe(
      "Wave",
    );
    act(() => links[1].focus());
    press("ArrowRight");
    expect(active()).toBe(links[2]);
    press("ArrowLeft");
    press("ArrowLeft");
    expect(active()).toBe(links[0]);
    expect(links[1].getAttribute("aria-current")).toBe("true");
  });
});

describe("Sheet", () => {
  function Harness() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button type="button" id="opener" onClick={() => setOpen(true)}>
          Edit domains
        </button>
        <a href="/elsewhere" id="outside">
          Outside
        </a>
        <Sheet open={open} onClose={() => setOpen(false)} title="New domain">
          <input id="name" aria-label="Name" />
          <button type="button" id="save">
            Save
          </button>
        </Sheet>
      </>
    );
  }
  const opener = () => document.getElementById("opener") as HTMLButtonElement;
  const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
  const open = () => {
    act(() => opener().focus());
    act(() => opener().click());
  };

  it("opens as a labelled modal dialog and focuses its first control", () => {
    render(<Harness />);
    expect(dialog()).toBeNull();
    open();
    const d = dialog()!;
    expect(d.getAttribute("aria-modal")).toBe("true");
    const titleId = d.getAttribute("aria-labelledby")!;
    expect(document.getElementById(titleId)?.textContent).toBe("New domain");
    // The close button comes first in the sheet.
    expect(active().getAttribute("aria-label")).toBe("Close");
  });

  it("makes the rest of the page inert while open", () => {
    render(<Harness />);
    open();
    expect(container.hasAttribute("inert")).toBe(true);
    expect(dialog()!.closest("[inert]")).toBeNull();
    press("Escape");
    expect(container.hasAttribute("inert")).toBe(false);
  });

  it("traps Tab inside the sheet in both directions", () => {
    render(<Harness />);
    open();
    const close = active();
    const save = document.getElementById("save")!;
    act(() => save.focus());
    press("Tab");
    expect(active()).toBe(close);
    press("Tab", { shiftKey: true });
    expect(active()).toBe(save);
  });

  it("closes on Escape and returns focus to the opener", () => {
    render(<Harness />);
    open();
    act(() => document.getElementById("name")!.focus());
    press("Escape");
    expect(dialog()).toBeNull();
    expect(active()).toBe(opener());
  });

  it("closes from the close button and the backdrop", () => {
    render(<Harness />);
    open();
    act(() => (active() as HTMLButtonElement).click());
    expect(dialog()).toBeNull();
    expect(active()).toBe(opener());
    open();
    const backdrop = dialog()!.previousElementSibling as HTMLElement;
    act(() => backdrop.click());
    expect(dialog()).toBeNull();
  });
});

describe("feedback primitives", () => {
  it("ProgressBar shows only while the shell is pending", () => {
    render(<ProgressBar />);
    expect(container.innerHTML).toBe("");
    render(
      <NavigationPending value={true}>
        <ProgressBar />
      </NavigationPending>,
    );
    expect(container.querySelector('[role="progressbar"]')).not.toBeNull();
  });

  it("Skeleton is decorative and sized by shape", () => {
    const text = renderToStaticMarkup(<Skeleton shape="text" lines={4} />);
    expect(text).toContain('aria-hidden="true"');
    expect(text.match(/<span/g)).toHaveLength(4);
    expect(renderToStaticMarkup(<Skeleton shape="chart" height={180} />)).toContain(
      "height:180px",
    );
  });

  it("Stat formats raw values in the shared format", () => {
    const out = renderToStaticMarkup(
      <StatRow>
        <Stat label="People" value={52764} format="number" />
        <Stat label="Median income" value={3947.53} format="money" />
        <Stat label="Interviewed" value={0.328} format="percent" note="of people" />
      </StatRow>,
    );
    expect(out).toContain("52 764");
    expect(out).toContain("R3 948");
    expect(out).toContain("32.8%");
    expect(out).toContain("of people");
  });

  it("Disclosure, EmptyState and ErrorState render their parts", () => {
    expect(
      renderToStaticMarkup(
        <Disclosure summary="Show table" defaultOpen>
          rows
        </Disclosure>,
      ),
    ).toMatch(/^<details[^>]* open=""><summary[^>]*>Show table<\/summary>/);
    expect(
      renderToStaticMarkup(<EmptyState title="No saved cohorts" body="Save one" />),
    ).toContain("No saved cohorts");
    const retry = vi.fn();
    render(
      <ErrorState
        title="Could not open this person"
        message="The backend did not answer."
        issues={["timeout"]}
        retry={retry}
        breadcrumbs={[{ label: "Overview", href: "/" }, { label: "Person 1" }]}
      />,
    );
    expect(container.querySelector('[role="alert"]')).not.toBeNull();
    expect(container.querySelector('[aria-current="page"]')?.textContent).toBe(
      "Person 1",
    );
    act(() => container.querySelector("button")!.click());
    expect(retry).toHaveBeenCalledOnce();
  });
});
