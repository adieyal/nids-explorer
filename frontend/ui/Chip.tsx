import Link from "next/link";
import styles from "./Chip.module.css";

// A filter or tag chip. Removable through a callback (from a client parent) or
// a link that drops it from the URL.
export function Chip({
  label,
  onRemove,
  removeHref,
  tone = "neutral",
}: {
  label: string;
  onRemove?: () => void;
  removeHref?: string;
  tone?: "neutral" | "accent";
}) {
  const removeLabel = `Remove ${label}`;
  return (
    <span className={`${styles.chip} ${styles[tone]}`}>
      <span className={styles.label}>{label}</span>
      {removeHref !== undefined ? (
        <Link href={removeHref} className={styles.remove} aria-label={removeLabel}>
          <span aria-hidden="true">×</span>
        </Link>
      ) : onRemove ? (
        <button
          type="button"
          className={styles.remove}
          onClick={onRemove}
          aria-label={removeLabel}
        >
          <span aria-hidden="true">×</span>
        </button>
      ) : null}
    </span>
  );
}
