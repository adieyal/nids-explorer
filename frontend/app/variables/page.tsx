"use client";
import { ExplorerPage } from "@/components/explorer";
import Variables from "@/components/variables";
export default function VariablesPage() {
  return (
    <ExplorerPage page="variables">
      {(view) => <Variables view={view} />}
    </ExplorerPage>
  );
}
