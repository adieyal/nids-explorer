import { PersonView } from "@/components/person";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";

export default async function PersonPage() {
  return <PersonView concepts={filterConcepts(await listConcepts())} />;
}
