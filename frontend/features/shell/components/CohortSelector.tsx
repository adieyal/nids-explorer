"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type FormEvent } from "react";
import { mutate } from "@/lib/api";
import type { Session } from "@/lib/protocol";
import { Select } from "@/ui";
import { formatNumber } from "@/ui/format";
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
  // The active cohort's one source today is the session cookie; phase 4 moves
  // it to the URL's `cohort=` parameter (docs/adr/0010).
  const active = session.active_cohort;
  return (
    <section className={styles.cohort}>
      <form onSubmit={activate}>
        <label className={styles.label} htmlFor="active-cohort">
          Active cohort
        </label>
        <Select
          id="active-cohort"
          name="cohort_id"
          className={styles.select}
          onChange={(event) => event.currentTarget.form?.requestSubmit()}
          defaultValue={active?.identifier ?? ""}
          key={active?.identifier ?? ""}
        >
          <option value="">Entire dataset</option>
          {session.saved_cohorts.map((saved) => (
            <option key={saved.identifier} value={saved.identifier}>
              {saved.name}
            </option>
          ))}
        </Select>
      </form>
      <p className={styles.note}>
        {active
          ? `${formatNumber(active.count)} fixed people, followed by person ID`
          : "Everyone in the four waves"}
        {" · "}
        <Link href="/saved-cohorts">Manage</Link>
      </p>
      {shownError && (
        <p className={styles.error} role="alert">
          {shownError}
        </p>
      )}
    </section>
  );
}
