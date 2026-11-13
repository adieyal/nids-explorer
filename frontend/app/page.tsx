"use client";
import { ExplorerPage } from "@/components/explorer";
import Overview from "@/components/overview";
export default function OverviewPage() {
  return (
    <ExplorerPage page="overview">
      {(view, refresh) => <Overview view={view} onSaved={refresh} />}
    </ExplorerPage>
  );
}
