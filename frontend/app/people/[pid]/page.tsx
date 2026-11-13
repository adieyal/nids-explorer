"use client";
import { ExplorerPage } from "@/components/explorer";
import PersonProfile from "@/components/person";
export default function PersonPage() {
  return (
    <ExplorerPage page="person">
      {(view) => <PersonProfile view={view} />}
    </ExplorerPage>
  );
}
