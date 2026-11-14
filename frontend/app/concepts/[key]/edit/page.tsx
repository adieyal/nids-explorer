import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ConceptForm, getUserConcept } from "@/features/concepts";
import { href } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { PageHeader } from "@/ui";

type Props = {
  params: Promise<{ key: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Edit concept · NIDS explorer" };

// Edits a user concept; curated and automatic concepts have no edit page.
export default async function EditConceptPage({ params, searchParams }: Props) {
  const concept = await getUserConcept((await params).key);
  if (!concept) notFound();
  const scope = scopeQuery(await searchParams),
    page = href(`/concepts/${encodeURIComponent(concept.key)}`, scope);
  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Concepts", href: href("/concepts", scope) },
          { label: concept.title, href: page },
          { label: concept.status === "invalid" ? "Repair" : "Edit" },
        ]}
        title={concept.status === "invalid" ? `Repair “${concept.title}”` : `Edit “${concept.title}”`}
        description={<code>{concept.key}</code>}
      />
      <ConceptForm concept={concept} />
    </>
  );
}
