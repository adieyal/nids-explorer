import type { Metadata } from "next";
import { ConceptForm } from "@/features/concepts";
import { href } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { PageHeader } from "@/ui";

export const metadata: Metadata = { title: "New concept · NIDS explorer" };

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// A new user concept: a formula or a rule over other concepts.
export default async function NewConceptPage({ searchParams }: Props) {
  const scope = scopeQuery(await searchParams);
  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Concepts", href: href("/concepts", scope) },
          { label: "New concept" },
        ]}
        title="New concept"
        description="Define a concept of your own from other concepts. It can then be filtered, charted and used in cohorts like any other."
      />
      <ConceptForm />
    </>
  );
}
