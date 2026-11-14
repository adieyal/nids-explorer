import type { Metadata } from "next";
import { ConceptForm, getCopySource } from "@/features/concepts";
import { href } from "@/lib/api";
import { viewError } from "@/lib/page";
import { scopeQuery } from "@/lib/scope";
import { ErrorState, PageHeader } from "@/ui";

export const metadata: Metadata = { title: "New concept · NIDS explorer" };

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// A new user concept: a formula or a rule over other concepts. `?from=<key>`
// starts it as a copy of a curated derived concept (docs/design/phase6.md §5.1).
export default async function NewConceptPage({ searchParams }: Props) {
  const search = await searchParams,
    scope = scopeQuery(search),
    from = [search.from ?? []].flat()[0] || null,
    source = from === null ? null : await getCopySource(from).catch(viewError),
    crumbs = [
      { label: "Concepts", href: href("/concepts", scope) },
      { label: "New concept" },
    ],
    problem =
      source === null
        ? null
        : "message" in source
          ? source
          : source.provenance !== "curated" || source.definition === null
            ? { message: "Only a curated concept with a definition can be copied.", issues: [] }
            : null;
  if (problem)
    return (
      <>
        <PageHeader breadcrumbs={crumbs} title="New concept" />
        <ErrorState title={`Could not copy ${from}`} {...problem} />
      </>
    );
  return (
    <>
      <PageHeader
        breadcrumbs={crumbs}
        title="New concept"
        description="Define a concept of your own from other concepts. It can then be filtered, charted and used in cohorts like any other."
      />
      <ConceptForm
        copy={
          source && "definition" in source && source.definition !== null
            ? { title: `Copy of ${source.title}`, definition: source.definition }
            : undefined
        }
      />
    </>
  );
}
