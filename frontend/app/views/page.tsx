import type { Metadata } from "next";
import { ViewList, listViews } from "@/features/views";
import { href } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { Button, EmptyState, PageHeader, Panel } from "@/ui";

export const metadata: Metadata = { title: "Saved views · NIDS explorer" };

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// The saved views. Opening one applies it to the URL's cohort scope.
export default async function ViewsPage({ searchParams }: Props) {
  const [views, search] = await Promise.all([listViews(), searchParams]),
    scope = scopeQuery(search);
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Overview", href: href("/", scope) }, { label: "Saved views" }]}
        title="Saved views"
        description="A view keeps the overview’s wave and charts. Open one to apply it to the cohort in scope; the filters and the cohort are never part of a view."
      />
      {views.length ? (
        <Panel>
          <ViewList views={views} scope={scope} />
        </Panel>
      ) : (
        <EmptyState
          title="No saved views yet"
          body="On the overview, choose a wave and charts, then use Save view."
          action={<Button href={href("/", scope)}>Open the overview</Button>}
        />
      )}
    </>
  );
}
