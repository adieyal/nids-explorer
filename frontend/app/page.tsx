import { OverviewView } from "@/components/overview";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";

export default async function OverviewPage() {
  return <OverviewView concepts={filterConcepts(await listConcepts())} />;
}
