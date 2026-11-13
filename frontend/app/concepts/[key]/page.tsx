import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DEFAULT_CHARTS, withCharts } from "@/features/charts";
import {
  ConceptCoverage,
  ConceptDetail,
  conceptCoverage,
  ENTITY_LABELS,
  findConcept,
  KIND_LABELS,
} from "@/features/concepts";
import { AddToDomain } from "@/features/domains";
import { addFilterQuery } from "@/features/filters";
import { href } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { Button, PageHeader } from "@/ui";

type Props = {
  params: Promise<{ key: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const concept = await findConcept((await params).key);
  return {
    title: `${concept ? concept.title : "Concept not found"} · NIDS explorer`,
  };
}

// A concept: how it spreads across the four waves first, then its coverage
// and its sources with their code maps.
export default async function ConceptPage({ params, searchParams }: Props) {
  const concept = await findConcept((await params).key);
  if (!concept) notFound();
  // Links carry the URL's cohort scope back to the scoped pages.
  const scope = scopeQuery(await searchParams);
  const coverage = await conceptCoverage(concept.key);
  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Concepts", href: href("/concepts", scope) },
          { label: concept.title },
        ]}
        title={concept.title}
        description={
          <>
            <code>{concept.key}</code> · {KIND_LABELS[concept.kind]} ·{" "}
            {ENTITY_LABELS[concept.entity]}
            {concept.unit && ` · ${concept.unit}`}
            {concept.note && (
              <>
                <br />
                {concept.note}
              </>
            )}
          </>
        }
        actions={
          <>
            <Button href={href("/", addFilterQuery(concept.key, scope))}>Filter by</Button>
            <Button
              href={href(
                "/",
                withCharts(scope, [
                  ...DEFAULT_CHARTS,
                  `${concept.key}:waves`,
                ]),
              )}
            >
              Chart on overview
            </Button>
            <AddToDomain conceptKey={concept.key} />
          </>
        }
      />
      <ConceptCoverage concept={concept} coverage={coverage} />
      <ConceptDetail concept={concept} />
    </>
  );
}
