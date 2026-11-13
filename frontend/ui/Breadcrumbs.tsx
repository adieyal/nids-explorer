import Link from "next/link";
import styles from "./Breadcrumbs.module.css";

export type Crumb = { label: string; href?: string };

// The route hierarchy above the page. The last item is the current page.
export function Breadcrumbs({ items }: { items: Crumb[] }) {
  if (!items.length) return null;
  return (
    <nav aria-label="Breadcrumb" className={styles.nav}>
      <ol className={styles.list}>
        {items.map((item, index) => {
          const current = index === items.length - 1;
          return (
            <li key={`${index}-${item.label}`} className={styles.item}>
              {item.href !== undefined ? (
                <Link
                  href={item.href}
                  className={styles.link}
                  aria-current={current ? "page" : undefined}
                >
                  {item.label}
                </Link>
              ) : (
                <span
                  className={current ? styles.current : undefined}
                  aria-current={current ? "page" : undefined}
                >
                  {item.label}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
