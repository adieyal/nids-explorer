"use client";
import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { Session } from "@/lib/protocol";

export type NavigateOptions = {
  scroll?: boolean;
  replace?: boolean;
  // Re-render the shell too: the session changed (a cohort was saved or
  // activated through the /api rewrite).
  refresh?: boolean;
};

type ShellContextValue = {
  // Navigates in the shell's transition: the old view stays visible, dimmed
  // and aria-busy, and the progress bar shows until the new view renders.
  navigate: (href: string, options?: NavigateOptions) => void;
  // The sidebar element that a page fills through ShellSidebar.
  sidebarSlot: HTMLElement | null;
  // The saved cohorts and the active one, read on the server for this render.
  session: Session;
  // A client-fetched legacy view reports while it is loading.
  reportBusy: (busy: boolean) => void;
};

export const ShellContext = createContext<ShellContextValue | null>(null);

function useShell(caller: string) {
  const shell = useContext(ShellContext);
  if (!shell) throw new Error(`${caller} must render inside Shell.`);
  return shell;
}

// Wave, filter, tab and page changes navigate through the shell, so the
// progress bar and the dimmed view show while the server renders.
export function useNavigate() {
  return useShell("useNavigate").navigate;
}

export function useShellSession() {
  return useShell("useShellSession").session;
}

export function useReportBusy() {
  return useShell("useReportBusy").reportBusy;
}

// Renders a page's own controls in the shell sidebar (the drawer on narrow
// screens). A portal keeps them in the page's React tree, so their state and
// focus survive URL updates exactly as if they were rendered in place.
export function ShellSidebar({ children }: { children: ReactNode }) {
  const slot = useShell("ShellSidebar").sidebarSlot;
  return slot ? createPortal(children, slot) : null;
}
