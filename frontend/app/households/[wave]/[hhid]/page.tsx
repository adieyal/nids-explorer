"use client";
import { ExplorerPage } from "@/components/explorer";
import { Household } from "@/components/households";
export default function HouseholdPage() {
  return (
    <ExplorerPage page="household">
      {(view) => <Household view={view} />}
    </ExplorerPage>
  );
}
