"use client";
import type { MouseEvent, ReactNode } from "react";
import { useNavigate } from "@/features/shell";

// Plain links inside (including the SVG flows and the server-rendered chart
// links) navigate in the shell's transition, so the old view stays visible,
// dimmed, under the progress bar while the server renders the new one. The
// scroll position is kept. Downloads, new tabs, modified clicks, other origins
// and /api/ links are left to the browser.
export function PendingLinks({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  function onClickCapture(event: MouseEvent<HTMLDivElement>) {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    )
      return;
    const anchor = (event.target as Element).closest("a");
    if (
      !anchor ||
      anchor.hasAttribute("download") ||
      (anchor.getAttribute("target") ?? "_self") !== "_self"
    )
      return;
    const href = anchor.getAttribute("href");
    if (!href || href.startsWith("#")) return;
    const url = new URL(href, window.location.href);
    if (url.origin !== window.location.origin || url.pathname.startsWith("/api/"))
      return;
    // Stop here, before a Next <Link> inside handles the click itself.
    event.preventDefault();
    event.stopPropagation();
    navigate(url.pathname + url.search + url.hash, { scroll: false });
  }
  return <div onClickCapture={onClickCapture}>{children}</div>;
}
