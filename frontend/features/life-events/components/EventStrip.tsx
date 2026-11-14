import Link from "next/link";
import { href } from "@/lib/api";
import { Chip, Disclosure, Panel } from "@/ui";
import type { PersonEvents } from "../api";
import styles from "./LifeEvents.module.css";

// "Life events" (docs/design/phase6.md §12.1): one line per wave 2–4 in which
// the person has events, each a chip linking to the event's concept page. A
// person with none shows a muted line and how the events are defined. `scope`
// is the URL's cohort scope, which the links carry.
export function EventStrip({ events, scope }: { events: PersonEvents; scope: URLSearchParams }) {
  return (
    <Panel title="Life events">
      <div className={styles.body}>
        {events.waves.length > 0 ? (
          <ul className={styles.waves} aria-label="Life events by wave">
            {events.waves.map(({ wave, events: happened }) => (
              <li key={wave} className={styles.wave}>
                {happened.map(({ concept, title }) => (
                  <Link key={concept} href={href(`/concepts/${encodeURIComponent(concept)}`, scope)}>
                    <Chip label={`W${wave} · ${title}`} />
                  </Link>
                ))}
              </li>
            ))}
          </ul>
        ) : (
          <>
            <p className={styles.muted}>No life events recorded</p>
            <Disclosure summary="How events are defined">
              <ul className={styles.defined}>
                {events.defined.map((title) => (
                  <li key={title}>{title}</li>
                ))}
              </ul>
            </Disclosure>
          </>
        )}
      </div>
    </Panel>
  );
}
