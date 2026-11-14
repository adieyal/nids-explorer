"use client";
import { useEffect, useState } from "react";
import styles from "./SearchTrigger.module.css";

// The top-bar button that opens the palette. Ctrl/Cmd+K and "/" are handled
// by the shell, which owns the palette's state.
export function SearchTrigger({ onOpen }: { onOpen: () => void }) {
  // The platform is known only in the browser, so the server renders "Ctrl K".
  const [apple, setApple] = useState(false);
  useEffect(() => setApple(/Mac|iPhone|iPad/.test(navigator.userAgent)), []);
  return (
    <button
      type="button"
      className={styles.trigger}
      aria-haspopup="dialog"
      aria-keyshortcuts="Control+K Meta+K"
      onClick={onOpen}
    >
      <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
        <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
        <path d="M13 13l4.5 4.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <span className={styles.label}>Search</span>
      <kbd className={styles.hint} aria-hidden="true">
        {apple ? "⌘K" : "Ctrl K"}
      </kbd>
    </button>
  );
}
