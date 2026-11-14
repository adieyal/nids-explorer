// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Shell } from "./Shell";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const push = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams("cohort=c1"),
  useRouter: () => ({ push, replace: () => undefined }),
}));
vi.mock("@/lib/actions", () => ({ refresh: async () => undefined }));

describe("the shell's search entry", () => {
  let root: Root, host: HTMLDivElement;
  const dialog = () => host.querySelector("dialog")!,
    trigger = () => host.querySelector<HTMLButtonElement>('button[aria-haspopup="dialog"]')!,
    field = () => host.querySelector<HTMLInputElement>("#page-field")!;
  const press = (key: string, init: KeyboardEventInit = {}, target: Element | Document = document) => {
    const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
    act(() => {
      target.dispatchEvent(event);
    });
    return event;
  };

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
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => undefined, removeEventListener: () => undefined }));
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ q: "", groups: [] })))),
    );
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() =>
      root.render(
        <Shell cohortPanel={null}>
          <input id="page-field" />
          <div id="page-editor" contentEditable="true" />
        </Shell>,
      ),
    );
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  it("has a button that names the dialog and its shortcut", () => {
    expect(trigger().textContent).toContain("Search");
    expect(trigger().getAttribute("aria-keyshortcuts")).toBe("Control+K Meta+K");
    expect(trigger().querySelector("kbd")!.textContent).toBe("Ctrl K");
    expect(host.querySelector("#lookup-id")).toBeNull();
  });

  it("opens on a click and closes on Escape, returning focus to the button", () => {
    trigger().focus();
    act(() => trigger().click());
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(dialog().contains(document.activeElement)).toBe(true);
    press("Escape", {}, document.activeElement!);
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(document.activeElement).toBe(trigger());
  });

  it.each([{ ctrlKey: true }, { metaKey: true }])("toggles on Ctrl/Cmd+K from inside a text field (%o)", (modifier) => {
    field().focus();
    const opened = press("k", modifier, field());
    expect(opened.defaultPrevented).toBe(true);
    expect(dialog().hasAttribute("open")).toBe(true);
    press("k", modifier, document.activeElement!);
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(document.activeElement).toBe(field());
  });

  it('opens on "/" outside editable elements, without typing it', () => {
    const event = press("/", {}, document.body);
    expect(event.defaultPrevented).toBe(true);
    expect(dialog().hasAttribute("open")).toBe(true);
  });

  it('leaves "/" alone in a text field, an editor and with a modifier', () => {
    press("/", {}, field());
    press("/", {}, host.querySelector("#page-editor")!);
    press("/", { ctrlKey: true }, document.body);
    press("/", { altKey: true }, document.body);
    expect(dialog().hasAttribute("open")).toBe(false);
  });
});
