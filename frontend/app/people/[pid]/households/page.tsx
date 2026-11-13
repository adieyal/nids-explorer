"use client";
import { ExplorerPage } from "@/components/explorer";
import { HouseholdStory } from "@/components/households";
// Wave, association and residency select already-loaded snapshots in place.
const localParams = ["wave", "hhid", "residents"];
export default function PersonHouseholdsPage() {
  return (
    <ExplorerPage page="person_households" localParams={localParams}>
      {(view) => <HouseholdStory view={view} />}
    </ExplorerPage>
  );
}
