import type { Metadata } from "next";
import { CohortProblem, editorWave, scopeCohort } from "@/features/cohorts";
import { filterTexts } from "@/features/filters";
import { RuleWorkbench, ruleText } from "@/features/rules";
import { searchOf } from "@/lib/page";
import { readScope } from "@/lib/scope";
import { PageHeader, type Wave } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Rules · NIDS explorer" };

// The rule editor (docs/design/phase5.md §9.2). Its URL is its state: `wave`,
// `cohort` and the rule as `f=` texts, which the editor opens as readable
// text. Without `wave`, a cohort's own wave is viewed, else wave 4.
export default async function RulesPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    scope = readScope(search),
    { cohort, problem } = await scopeCohort(scope.cohort);
  const header = (
    <PageHeader
      title="Rules"
      description="Select people with a written rule, across waves if you need to, then save it as a cohort or a concept."
    />
  );
  if (problem)
    return (
      <>
        {header}
        <CohortProblem problem={problem} path="/rules" search={search} />
      </>
    );
  // The API's wave schema is 1–4.
  const wave = !search.has("wave") && cohort ? (cohort.wave as Wave) : editorWave(search);
  return (
    <>
      {header}
      <RuleWorkbench initialText={ruleText(filterTexts(search))} wave={wave} cohort={scope.cohort} />
    </>
  );
}
