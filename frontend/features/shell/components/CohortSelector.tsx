"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type FormEvent } from "react";
import { mutate } from "@/lib/api";
import type { Session } from "@/lib/protocol";
import { number } from "@/ui/format";
import { useNavigate } from "./ShellContext";
import styles from "./CohortSelector.module.css";

// Choosing a cohort applies it at once: the backend sets the cookie and returns
// the path to reload, which renders again with the shell.
export function CohortSelector({ session }: { session: Session }) {
  const pathname = usePathname(),
    navigate = useNavigate(),
    // Stamped with its path: a new route starts without the old error.
    [actionError, setActionError] = useState({ pathname: "", message: "" });
  async function activate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError({ pathname, message: "" });
    try {
      const form = new FormData(event.currentTarget);
      form.set("return_to", pathname);
      const target = await mutate("/saved-cohorts/activate", form);
      navigate(target, { refresh: true });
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
            defaultValue={session.active_cohort?.identifier ?? ""}
            key={session.active_cohort?.identifier ?? ""}
          >
            <option value="">Entire dataset</option>
            {session.saved_cohorts.map((saved) => (
              <option key={saved.identifier} value={saved.identifier}>
                {saved.name} · {number(saved.count)} people
              </option>
            ))}
          </select>
        </label>
      </form>
      {session.active_cohort && (
        <p className={styles.note}>
          {session.active_cohort.name} · {number(session.active_cohort.count)} fixed
          people
        </p>
      )}
      <Link className={styles.manage} href="/saved-cohorts">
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
