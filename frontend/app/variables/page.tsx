import Variables, { type VariableColumn } from "@/components/variables";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { href, type View } from "@/lib/api";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { readScope, scopeQuery } from "@/lib/scope";
import { ErrorState, PageHeader } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// The guide shows one row per consolidated column, but the API pages
// definitions (one per column per wave, 60 a page) sorted by their wave-prefixed
// source names, so a column's waves sit on different pages. The matching
// definitions are fetched in parallel, up to MAX_PAGES pages, and grouped here.
const MAX_PAGES = 20;
const COLUMNS_PER_PAGE = 40;

function group(records: View<"variables">["data"]["records"]): VariableColumn[] {
  const columns = new Map<string, VariableColumn>();
  for (const record of records) {
    const key = `${record.module}:${record.name}`,
      column = columns.get(key) ?? { key, module: record.module, name: record.name, records: [] };
    column.records.push(record);
    columns.set(key, column);
  }
  return [...columns.values()]
    .map((column) => ({
      ...column,
      records: [...column.records].sort((a, b) => a.wave - b.wave),
    }))
    .sort(
      (a, b) => a.module.localeCompare(b.module) || a.name.localeCompare(b.name),
    );
}

export default async function VariablesPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    page = Math.max(1, Number(search.get("page")) || 1),
    backendPage = (number: number) => {
      const query = new URLSearchParams(search);
      query.set("page", String(number));
      return loadPage("variables", "/variables", query);
    };
  // The API resolves the cohort in scope on every request, so a missing or
  // invalid one is shown as such here too.
  const scope = await loadScope(readScope(search));
  if (scope.problem)
    return (
      <>
        <PageHeader title="Variables" />
        <CohortProblem problem={scope.problem} path="/variables" search={search} />
      </>
    );
  const first = await backendPage(1).catch(viewError);
  if (!("page" in first))
    return (
      <ErrorState
        title="Could not open this view"
        {...first}
        breadcrumbs={[{ label: "Overview", href: href("/", scopeQuery(search)) }]}
      />
    );
  // Nothing is listed before a search or a module is chosen.
  const { search: text, selected_module: module, pages, total } = first.data;
  if (!text && module === "all")
    return <Variables view={first} columns={null} page={1} pages={1} truncated={false} />;
  const fetched = Math.min(pages, MAX_PAGES),
    rest = await Promise.all(
      Array.from({ length: fetched - 1 }, (_, index) => backendPage(index + 2)),
    ),
    records = [first, ...rest].flatMap((view) => view.data.records),
    columns = group(records),
    columnPages = Math.max(1, Math.ceil(columns.length / COLUMNS_PER_PAGE)),
    shown = Math.min(page, columnPages);
  return (
    <Variables
      view={first}
      columns={columns.slice((shown - 1) * COLUMNS_PER_PAGE, shown * COLUMNS_PER_PAGE)}
      columnCount={columns.length}
      page={shown}
      pages={columnPages}
      truncated={pages > MAX_PAGES ? records.length : false}
      definitions={total}
    />
  );
}
