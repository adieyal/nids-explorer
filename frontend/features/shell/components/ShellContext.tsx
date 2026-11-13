"use client";
import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { Filters, Meta } from "@/lib/api";

// What the shell chrome needs from the loaded page view.
export type Chrome = { filters: Filters; meta: Meta; refresh: () => void };

type ShellContextValue = {
  publish: (chrome: Chrome | null) => void;
  // The sidebar element that a page fills through ShellSidebar.
  sidebarSlot: HTMLElement | null;
};

export const ShellContext = createContext<ShellContextValue | null>(null);

function useShell(caller: string) {
  const shell = useContext(ShellContext);
  if (!shell) throw new Error(`${caller} must render inside Shell.`);
  return shell;
}

// A page view publishes its filters, metadata and refresh to the shell chrome.
export function usePublishChrome() {
  return useShell("usePublishChrome").publish;
}

// Renders a page's own controls in the shell sidebar (the drawer on narrow
// screens). A portal keeps them in the page's React tree, so their state and
// focus survive URL updates exactly as if they were rendered in place.
export function ShellSidebar({ children }: { children: ReactNode }) {
  const slot = useShell("ShellSidebar").sidebarSlot;
  return slot ? createPortal(children, slot) : null;
}
