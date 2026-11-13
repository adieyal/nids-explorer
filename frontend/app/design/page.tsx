import { notFound } from "next/navigation";
import {
  Button,
  Checkbox,
  Chip,
  Disclosure,
  EmptyState,
  Field,
  PageHeader,
  Panel,
  Select,
  Skeleton,
  Stat,
  StatRow,
  Tabs,
  TextInput,
  WaveSwitcher,
} from "@/ui";
import {
  BarList,
  Heatmap,
  Legend,
  Sparkline,
  StackedBars,
  WaveGrid,
  WaveRuler,
} from "@/ui/charts";

// A preview of the ui/ primitives with fixed sample numbers, for building and
// checking pages against. Off unless NIDS_DESIGN_PREVIEW=1, so it never shows
// in normal use.
export default function DesignPreview() {
  if (process.env.NIDS_DESIGN_PREVIEW !== "1") notFound();
  const employment = [
    { key: "inactive", label: "Not economically active", count: 11594, share: 0.478 },
    { key: "employed", label: "Employed", count: 8350, share: 0.344 },
    { key: "unemployed", label: "Unemployed (strict)", count: 2694, share: 0.111 },
    { key: "discouraged", label: "Unemployed (discouraged)", count: 1617, share: 0.067 },
    { key: "none", label: "No record", count: 10427, share: 0.198, missing: "no_record" as const },
    { key: "code", label: "Missing code", count: 18082, share: 0.343, missing: "code" as const },
  ];
  const marital = [
    { key: "married", label: "Married", slot: 1 as const },
    { key: "cohabiting", label: "Living with partner", slot: 2 as const },
    { key: "widowed", label: "Widowed", slot: 3 as const },
    { key: "divorced", label: "Divorced or separated", slot: 4 as const },
    { key: "never", label: "Never married", slot: 5 as const },
    { key: "missing", label: "Missing", slot: "missing" as const },
  ];
  const maritalRows = [
    [5310, 1402, 1190, 431, 8805, 210],
    [5544, 1688, 1277, 470, 10121, 3460],
    [6402, 2101, 1489, 553, 13310, 1902],
    [7120, 2405, 1630, 611, 16290, 2117],
  ].map((counts, i) => ({
    label: `W${i + 1}`,
    segments: marital.map((state, k) => ({ key: state.key, label: state.label, count: counts[k] })),
  }));
  const ages = ["15–24", "25–34", "35–44", "45–54", "55–64"];
  const statuses = ["Employed", "Unemployed (strict)", "Unemployed (discouraged)", "Not economically active"];
  const crosstab = [
    [1120, 640, 410, 6230],
    [2890, 820, 470, 1310],
    [2410, 520, 330, 980],
    [1390, 410, 250, 1020],
    [540, 190, 120, 2050],
  ];

  return (
    <main style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: "var(--space-6)", maxWidth: 1200 }}>
      <PageHeader
        title="Design preview"
        description="Every ui/ primitive with fixed sample numbers."
        breadcrumbs={[{ label: "Overview", href: "/" }, { label: "Design preview" }]}
        actions={
          <>
            <Button>Save cohort</Button>
            <Button variant="primary" href="/cohort">
              Follow over time
            </Button>
          </>
        }
        toolbar={
          <WaveSwitcher
            wave={2}
            hrefFor={(w) => `/design?wave=${w}`}
            counts={{ 1: 31141, 2: 35216, 3: 42736, 4: 52764 }}
          />
        }
      />
      <StatRow>
        <Stat label="Selected people" value={35216} format="number" />
        <Stat label="Interviewed" value={0.81} format="percent" />
        <Stat label="Median household income" value={3947.53} format="money" note="per month" />
        <Stat label="Households" value={11895} format="number" />
      </StatRow>
      <Tabs
        label="Views"
        items={[
          { label: "Flows", href: "/design?v=flows", current: true },
          { label: "Matrix", href: "/design?v=matrix", current: false },
          { label: "Individuals", href: "/design?v=individuals", current: false },
        ]}
      />

      <section id="barlist" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(320px, 100%), 1fr))", gap: 16, alignItems: "start" }}>
        <Panel title="Employment status">
          <BarList rows={employment} total={24255} caption="Employment status" />
        </Panel>
        <div style={{ width: 320 }}>
          <Panel title="At 320 px">
            <BarList
              rows={employment.map((row) => ({ ...row, href: `/design?state=${row.key}` }))}
              total={24255}
              colour={3}
              caption="Employment status"
            />
          </Panel>
        </div>
        <Panel title="Highest education (collapses after 8)">
          <BarList
            total={42249}
            caption="Highest education"
            rows={[
              "No schooling", "Grade 1", "Grade 3", "Grade 5", "Grade 7", "Grade 9",
              "Grade 10", "Grade 11", "Matric", "Certificate", "Diploma", "Degree",
            ].map((label, i) => ({ key: label, label, count: 900 + ((i * 1237) % 5200), share: (900 + ((i * 1237) % 5200)) / 42249 }))}
          />
        </Panel>
      </section>

      <section id="stacked">
        <Panel title="Marital status across waves">
          <StackedBars rows={maritalRows} states={marital} percent />
        </Panel>
      </section>

      <section id="heatmap">
        <Panel title="Employment by age, wave 2">
          <Heatmap
            rowLabel="Age"
            colLabel="Employment status"
            rows={ages}
            cols={statuses}
            cells={crosstab}
            basis="col"
            basisHref={(b) => `/design?pct=${b}`}
          />
        </Panel>
      </section>

      <section id="wavegrid">
        <Panel title="Person timeline" padding="none">
          <WaveGrid
            current={3}
            rows={[
              { key: "age", label: "Age", cells: { 1: "51", 2: "54", 3: "55", 4: "58" }, spark: [51, 54, 55, 58] },
              { key: "income", label: "Household income", cells: { 1: "R2 310", 2: "Not recorded", 3: "R3 120", 4: "R3 948" }, spark: [2310, null, 3120, 3948] },
              { key: "employment", label: "Employment status", cells: { 1: "Employed", 2: "Employed", 3: "Unemployed (discouraged)", 4: "Not economically active" } },
            ]}
          />
        </Panel>
      </section>

      <section id="small" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(320px, 100%), 1fr))", gap: 16, alignItems: "start" }}>
        <Panel title="Wave rulers">
          <div style={{ display: "grid", gap: 12 }}>
            <WaveRuler present={{ 1: true, 2: true, 3: true, 4: true }} />
            <WaveRuler present={{ 1: false, 2: false, 3: false, 4: true }} />
            <WaveRuler present={{ 1: true, 2: "partial", 3: false, 4: true }} size="md" hrefFor={(w) => `/design?wave=${w}`} />
          </div>
        </Panel>
        <Panel title="Sparklines">
          <div style={{ display: "flex", gap: 24, alignItems: "center" }}>
            <Sparkline values={[51, 54, 55, 58]} highlight={4} />
            <Sparkline values={[2310, null, 3120, 3948]} highlight={3} />
            <Sparkline values={[null, 12, null, null]} />
          </div>
        </Panel>
        <Panel title="Legend">
          <Legend
            items={[
              { label: "Employed", slot: 1 },
              { label: "Unemployed", slot: 2 },
              { label: "Not economically active", slot: 3 },
              { label: "No record", slot: "missing" },
              { label: "Recorded deceased", slot: "deceased" },
            ]}
          />
        </Panel>
      </section>

      <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(320px, 100%), 1fr))", gap: 16, alignItems: "start" }}>
        <Panel title="Controls">
          <div style={{ display: "grid", gap: 12 }}>
            <Field label="Viewed wave" hint="Counts follow this wave">
              <Select defaultValue="2">
                <option value="1">Wave 1</option>
                <option value="2">Wave 2</option>
              </Select>
            </Field>
            <Field label="Search variables" error="Type at least two characters">
              <TextInput placeholder="e.g. income" />
            </Field>
            <Checkbox label="Hide unrecorded fields" description="Fields with no value in this wave" defaultChecked />
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <Chip label="Age 13–19" removeHref="/design" />
              <Chip label="Employment status: Employed" tone="accent" removeHref="/design" />
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <Button variant="primary">Primary</Button>
              <Button>Secondary</Button>
              <Button variant="ghost">Ghost</Button>
              <Button variant="danger" size="sm">Delete</Button>
              <Button pending>Saving</Button>
            </div>
          </div>
        </Panel>
        <Panel title="Feedback">
          <div style={{ display: "grid", gap: 16 }}>
            <Skeleton shape="text" />
            <Skeleton shape="chart" height={140} />
            <EmptyState title="No saved cohorts yet" body="Save a selection from the overview to reuse it here." />
            <Disclosure summary="Show table">Rows go here.</Disclosure>
          </div>
        </Panel>
      </section>
    </main>
  );
}
