"use client";
import { createContext, useContext } from "react";
import styles from "./ProgressBar.module.css";

// The shell's navigation pending state. The shell provides it
// (<NavigationPending value={isPending}>) from its transitions; ui/ can't
// import the shell, so the context lives here.
export const NavigationPending = createContext(false);

// A 2 px bar under the top bar while a navigation or filter change is pending.
// It appears after a short delay so fast transitions don't flash. Render it
// inside the top bar, which must be position: relative.
export function ProgressBar() {
  const pending = useContext(NavigationPending);
  if (!pending) return null;
  return (
    <div
      className={styles.track}
      role="progressbar"
      aria-label="Loading the new view"
    >
      <span className={styles.bar} />
    </div>
  );
}
