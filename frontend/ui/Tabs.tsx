import Link from "next/link";
import styles from "./Tabs.module.css";

export type TabItem = { label: string; href: string; current: boolean };

// Navigation between views of one page. Each tab is a link, so the URL stays
// the state and the browser's own Tab and Enter keys work; the current tab has
// aria-current. For filters within a view use SegmentedControl.
export function Tabs({ items, label }: { items: TabItem[]; label: string }) {
  return (
    <nav aria-label={label} className={styles.tabs}>
      <ul className={styles.list}>
        {items.map((item) => (
          <li key={item.href} className={styles.item}>
            <Link
              href={item.href}
              className={styles.tab}
              aria-current={item.current ? "page" : undefined}
            >
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
