"use client";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import styles from "./Sheet.module.css";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

// A side sheet for editors (the domain editor). While open, the rest of the
// page is inert, Tab cycles inside the sheet, Escape and the backdrop close
// it, and focus returns to whatever opened it.
export function Sheet({
  open,
  onClose,
  title,
  side = "right",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  side?: "right";
  children?: ReactNode;
}) {
  const titleId = useId(),
    panel = useRef<HTMLDivElement>(null),
    host = useRef<HTMLDivElement | null>(null),
    [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  useEffect(() => {
    if (!open || !host.current) return;
    const opener = document.activeElement as HTMLElement | null;
    // Everything else under <body> becomes inert; restore what was there.
    const made = Array.from(document.body.children).filter(
      (element) => element !== host.current && !element.hasAttribute("inert"),
    );
    for (const element of made) element.setAttribute("inert", "");
    const first = panel.current?.querySelector<HTMLElement>(FOCUSABLE);
    (first ?? panel.current)?.focus();
    return () => {
      for (const element of made) element.removeAttribute("inert");
      if (opener?.isConnected) opener.focus();
    };
  }, [open, mounted]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key !== "Tab" || !panel.current) return;
    const items = Array.from(
      panel.current.querySelectorAll<HTMLElement>(FOCUSABLE),
    );
    if (!items.length) {
      event.preventDefault();
      panel.current.focus();
      return;
    }
    const first = items[0],
      last = items[items.length - 1],
      active = document.activeElement;
    if (event.shiftKey && (active === first || active === panel.current)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  if (!mounted || !open) return null;
  return createPortal(
    <div
      ref={(element) => {
        host.current = element;
      }}
      className={styles.layer}
    >
      <div className={styles.backdrop} onClick={onClose} aria-hidden="true" />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`${styles.sheet} ${styles[side]}`}
        onKeyDown={onKeyDown}
      >
        <div className={styles.head}>
          <h2 id={titleId} className={styles.title}>
            {title}
          </h2>
          <button
            type="button"
            className={styles.close}
            onClick={onClose}
            aria-label="Close"
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>
        <div className={styles.body}>{children}</div>
      </div>
    </div>,
    document.body,
  );
}
