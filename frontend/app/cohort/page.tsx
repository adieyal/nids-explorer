"use client";
import { ExplorerPage } from "@/components/explorer";
import Cohort from "@/components/cohort";
export default function CohortPage() {
  return (
    <ExplorerPage page="cohort">
      {(view, refresh) => <Cohort view={view} onSaved={refresh} />}
    </ExplorerPage>
  );
}
