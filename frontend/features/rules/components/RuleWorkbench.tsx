"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { useState } from "react";
import { href } from "@/lib/api";
import { Button, Panel, WaveSwitcher, type Wave } from "@/ui";
import type { RuleCheck } from "../api";
import { checkedQuery } from "../params";
import { RuleCheckPanel } from "./RuleCheckPanel";
import { RuleEditor } from "./RuleEditor";
import { SaveRule } from "./SaveRule";
import styles from "./Rules.module.css";

// The rules page's interactive part (docs/design/phase5.md §9.2). The text
// starts as the URL's rule; once it checks, the URL's `f=` is replaced with
// the check's compact texts in place, so the URL is the rule, and the wave
// links and "Open in overview" carry it.
export function RuleWorkbench({
  initialText,
  wave,
  cohort,
}: {
  initialText: string;
  wave: Wave;
  cohort: string | null;
}) {
  const pathname = usePathname(),
    search = useSearchParams(),
    [text, setText] = useState(initialText),
    [result, setResult] = useState<RuleCheck | null>(null);

  function checked(next: RuleCheck | null) {
    setResult(next);
    const query = next && checkedQuery(new URLSearchParams(window.location.search), next);
    if (query) window.history.replaceState(null, "", href(pathname, query));
  }

  return (
    <div className={styles.workbench}>
      <Panel
        title="Rule"
        actions={
          <WaveSwitcher
            wave={wave}
            hrefFor={(w) => href(pathname, search, { wave: w })}
          />
        }
      >
        <p className={styles.hint}>
          People with a record in wave {wave} who match the rule. Write{" "}
          <code>age in 13..19 and employment_status = employed</code>, or quantify over waves:{" "}
          <code>exists waves a &lt; b: marital_status@a = married and marital_status@b = divorced_separated</code>.
          Press Ctrl+Space for suggestions.
        </p>
        <RuleEditor
          value={text}
          mode="rule"
          wave={wave}
          cohort={cohort}
          onChange={setText}
          onCheck={checked}
        />
        {result && <RuleCheckPanel result={result} text={text} wave={wave} cohort={cohort} />}
        {result?.ok && (
          <div className={styles.actions}>
            <Button href={href("/", search, { wave })}>Open in overview</Button>
          </div>
        )}
      </Panel>
      <SaveRule result={result} wave={wave} />
    </div>
  );
}
