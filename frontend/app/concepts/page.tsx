import type { Metadata } from "next";
import { ConceptCatalogue, listConcepts } from "@/features/concepts";

export const metadata: Metadata = { title: "Concepts · NIDS explorer" };

export default async function ConceptsPage() {
  const concepts = await listConcepts();
  return (
    <main id="main" tabIndex={-1}>
      <ConceptCatalogue concepts={concepts} />
    </main>
  );
}
