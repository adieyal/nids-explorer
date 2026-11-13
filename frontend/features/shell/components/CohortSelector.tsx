"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { mutate, type Meta } from "@/lib/api";
import { number } from "@/ui/format";
import styles from "./CohortSelector.module.css";

// Choosing a cohort applies it at once: the backend sets the cookie and returns
// the path to reload.
export function CohortSelector({
  meta,
  refresh,
}: {
  meta: Meta;
  refresh: () => void;
}) {
  const pathname = usePathname(),
    router = useRouter(),
    // Stamped with its path: a new route starts without the old error.
    [actionError, setActionError] = useState({ pathname: "", message: "" });
  async function activate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError({ pathname, message: "" });
    try {
      const form = new FormData(event.currentTarget);
      form.set("return_to", pathname);
      const target = await mutate("/saved-cohorts/activate", form);
      refresh();
      router.push(target);
    } catch (error) {
      setActionError({
        pathname,
        message:
          error instanceof Error ? error.message : "Could not change cohort.",
      });
    }
  }
  const shownError =
    actionError.pathname === pathname ? actionError.message : "";
  return (
    <section className={styles.cohort}>
      <form onSubmit={activate}>
        <label>
          Active cohort
          <select
            name="cohort_id"
            onChange={(event) => event.currentTarget.form?.requestSubmit()}
            defaultValue={meta.active_cohort?.identifier ?? ""}
            key={meta.active_cohort?.identifier ?? ""}
          >
            <option value="">Entire dataset</option>
            {meta.saved_cohorts.map((saved) => (
              <option key={saved.identifier} value={saved.identifier}>
                {saved.name} · {number(saved.count)} people
              </option>
            ))}
          </select>
        </label>
      </form>
      {meta.active_cohort && (
        <p className={styles.note}>
          {meta.active_cohort.name} · {number(meta.active_cohort.count)} fixed
          people
        </p>
      )}
      <Link prefetch={false} className={styles.manage} href="/saved-cohorts">
        Manage saved cohorts
      </Link>
      {shownError && (
        <p className={styles.error} role="alert">
          {shownError}
        </p>
      )}
    </section>
  );
}
