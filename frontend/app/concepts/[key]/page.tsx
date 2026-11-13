import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  ConceptCoverage,
  ConceptDetail,
  conceptCoverage,
  findConcept,
} from "@/features/concepts";

type Props = { params: Promise<{ key: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const concept = await findConcept((await params).key);
  return {
    title: `${concept ? concept.title : "Concept not found"} · NIDS explorer`,
  };
}

export default async function ConceptPage({ params }: Props) {
  const concept = await findConcept((await params).key);
  if (!concept) notFound();
  const coverage = await conceptCoverage(concept.key);
  return (
    <main id="main" tabIndex={-1}>
      <nav aria-label="Breadcrumb">
        <Link prefetch={false} href="/concepts">
          Concept catalogue
        </Link>
      </nav>
      <ConceptDetail concept={concept} />
      <ConceptCoverage concept={concept} coverage={coverage} />
    </main>
  );
}
