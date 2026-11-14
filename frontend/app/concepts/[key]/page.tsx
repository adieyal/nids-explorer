import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DEFAULT_CHARTS, withCharts } from "@/features/charts";
import {
  ConceptActions,
  ConceptCoverage,
  ConceptDefinition,
  ConceptDetail,
  conceptCoverage,
  ENTITY_LABELS,
  findConcept,
  getCopySource,
  getUserConcept,
  KIND_LABELS,
  type UserConcept,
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
  const key = (await params).key;
  const concept = (await findConcept(key)) ?? (await getUserConcept(key));
  return {
    title: `${concept ? concept.title : "Concept not found"} · NIDS explorer`,
  };
}

// A concept: how it spreads across the four waves first, then its coverage
// and its sources with their code maps.
export default async function ConceptPage({ params, searchParams }: Props) {
  const key = (await params).key;
  const concept = await findConcept(key);
  // Links carry the URL's cohort scope back to the scoped pages.
  const scope = scopeQuery(await searchParams);
  if (!concept) {
    const mine = await getUserConcept(key);
    if (!mine) notFound();
    return <UserConceptPage concept={mine} scope={scope} />;
  }
  const [coverage, source] = await Promise.all([
    conceptCoverage(concept.key),
    getCopySource(concept.key),
  ]);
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
            {source.definition !== null && (
              <Button href={href("/concepts/new", scope, { from: concept.key })}>
                Copy to my concepts
              </Button>
            )}
          </>
        }
      />
      <ConceptCoverage concept={concept} coverage={coverage} />
      <ConceptDetail concept={concept} />
    </>
  );
}

// A user concept: its definition and status, and for a concept that checks,
// the same coverage as a curated one. Edit and Delete belong to user concepts.
async function UserConceptPage({
  concept,
  scope,
}: {
  concept: UserConcept;
  scope: URLSearchParams;
}) {
  const coverage = concept.status === "ok" ? await conceptCoverage(concept.key) : null;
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
            <code>{concept.key}</code>
            {concept.status === "ok" ? (
              <>
                {" "}
                · {KIND_LABELS[concept.kind]} · {ENTITY_LABELS[concept.entity]}
                {concept.unit && ` · ${concept.unit}`}
              </>
            ) : (
              " · Needs repair"
            )}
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
            {concept.status === "ok" && (
              <>
                <Button href={href("/", addFilterQuery(concept.key, scope))}>Filter by</Button>
                <Button
                  href={href("/", withCharts(scope, [...DEFAULT_CHARTS, `${concept.key}:waves`]))}
                >
                  Chart on overview
                </Button>
                <AddToDomain conceptKey={concept.key} />
              </>
            )}
            <ConceptActions
              conceptKey={concept.key}
              title={concept.title}
              editHref={href(`/concepts/${encodeURIComponent(concept.key)}/edit`, scope)}
            />
          </>
        }
      />
      <ConceptDefinition concept={concept} />
      {concept.status === "ok" && coverage && (
        <ConceptCoverage concept={concept} coverage={coverage} />
      )}
    </>
  );
}
