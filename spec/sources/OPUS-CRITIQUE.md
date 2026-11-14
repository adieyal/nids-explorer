I went through the overview, cohorts over time, a person page (314585), that person's households across waves, a household page (4/401818), the variable guide and saved cohorts. I also read how domains and filters are defined in the code.

**Headline:** the database has about 3,500 variables across 18 tables (adult questionnaire 1,420, household questionnaire 1,118, and so on). The UI exposes 6 overview filters, 16 hand-picked indicators, and one variable you can track over time: employment. The craft is high and the caveats are careful, but the explorer lets you see only a small fraction of the data.

## 1. Missing features: what more the data could give

- **Any variable, anywhere.** The variable guide is search-only. Each variable should show its distribution per wave, with buttons for "filter by this", "chart this" and "track over time". This is the single biggest unlock.
- **Transitions for any category, not just employment.** The dot diagram is good, but it is hard-wired to `empl_stat`. Marital status, health, electricity, household size and income quintile all deserve the same view, plus a Sankey and a wave-to-wave transition matrix (for example, income quintile mobility).
- **Person timeline across waves.** Domain cards show one wave at a time. A grid with indicators as rows and waves as columns, with sparklines, would show change at a glance.
- **Derived life events.** Births, deaths, marriages and divorces, household moves (from resident overlap, which `household_transitions` already has), job gained or lost, entering and leaving school. Events are what longitudinal users actually ask about.
- **Households as a first-class perspective.** There are no household cohorts, no household overview charts, and no domain cards on the household page, even though housing and income indicators are household-level. Also missing is a network view of how households split and merge across all four waves; today you only see adjacent wave links, as cards.
- **Kinship beyond the household.** Parent and partner IDs that point to other households could build a cross-household family graph, such as children living apart from a living mother.
- **Compare cohorts side by side.** Show cohort A against cohort B on every chart and card.
- **Attrition view.** Who drops out, and how they differ at baseline.
- **Data-quality flags.** Person 314585 goes from "Grade 1" in wave 1 to "No schooling" in waves 2–4. Flag regressions, age jumps and gender flips instead of showing them silently.
- **Optional survey weights.** NIDS ships weights. A clearly labelled "weighted" toggle would let charts estimate the population, not just describe the sample.

## 2. Where the UX is clumsy

- **About 240px of chrome before any content on every page:** the header, a lookup band, and a full band for the active cohort. The marketing hero ("People, households, and the years between.") then pushes the actual tool below the fold.
- **Redundant submit buttons.** "Apply filters", "Use cohort", "Sort people", "Show people", "Show fields" and "Rebuild baseline cohort" all sit beside controls that, per the docs, already update automatically.
- **Source-field tables are huge.** The person page is about 9,700px tall, mostly rows of "Not recorded". It needs a "hide empty" toggle and a diff between waves.
- **"Back to cohort" is misleading.** It appears even when you arrived directly, and just links to the overview. Breadcrumbs would fix this.
- **Inconsistent labels.** Charts show raw codes ("Unemployed_Discoura…" truncated, "Unemployed_Strict"), while the filters say "Unemployed: discouraged". Capitalisation varies ("Not Economically Active").
- **Counts without percentages** in the overview charts, and no crosstabs (for example, employment by gender).
- **The household story shows one wave at a time.** Four family diagrams side by side would show change better than flicking between them. The diagram canvas is also oversized for small families (four nodes in a 560px box).
- **Saved cohorts are write-only.** You can't delete, rename, edit, duplicate or combine them.
- **"Nominal · Individual"** under household income on the household page is confusing.
- **A hard reload shows "Loading this view…"** before anything renders, because rendering is client-side only.

## 3. Malleable software

The core move is to turn the three hard-coded things into user-editable data. Cohorts are already partly there; domains are Python constants in `explorer/domains.py`, and filters are fixed form fields.

- **Concepts (the vocabulary layer).** A named idea like `marital` maps to the right column in each wave: `r_marstt` in waves 1–3, `r_mar` in wave 4. Codes are mapped too, so "divorced" means the same thing everywhere. Build this first: rules and domains are both unreliable without it, because same-named fields differ between waves.
- **Domains** become lists of concepts that you build. Add an "Add to domain…" action on every variable in the guide.
- **Cohorts** come in two kinds: dynamic (rule re-evaluated) and snapshot (frozen person IDs, as today). Add set operations: union, intersect, minus.
- **Views** are saved chart or table specs over any cohort: which concept, which waves, which chart type, split by what.
- **Derived variables** like a dependency ratio or income per capita, usable everywhere a concept is.

A rule language in three layers would cover your examples:

```
# 1. Person-wave predicates
cohort employed_teens = person where age in 13..19 and employment = employed @ wave 2

# 2. Temporal patterns across waves
cohort recently_divorced = person where
  exists waves a < b: marital@a in {married, cohabiting} and marital@b in {divorced, separated}

# 3. Relations over the household graph
cohort divorced_and_moved = recently_divorced where moved(a, b)
define moved(a, b) = resident_overlap(household@a, household@b) < 0.5
```

I'd compile it to DuckDB SQL rather than build a graph engine. Show the generated SQL, update a live count as you type, and allow raw SQL as an escape hatch.

Two caveats for the design:

- **"Over a period" means between interviews.** There are only four waves, roughly two to three years apart, so these are transitions between observations, not dated events.
- **"Moved household" can't compare household IDs.** They change every wave, so it has to be defined by resident overlap, as above.

## 4. UI improvements

- **One compact top bar** with a single search box (Cmd-K) that finds person IDs, household IDs, variables and cohorts. Move the active cohort and its filters into a slim left sidebar shown as removable chips.
- **Drop the hero and the explicit submit buttons.** Lead with the stats and charts.
- **Charts:** show percentages alongside counts, small multiples by wave, and a "split by" control on every chart.
- **Person page:** a timeline grid in place of four cards plus tabs, a domain picker that includes your own domains, and source fields collapsed with empty rows hidden.
- **Household page:** a four-wave filmstrip of family diagrams, and the household's domain cards.
- **Tables:** denser rows, a column chooser (pick any concept), and an export of exactly what is shown.

If you want to take this further, I'd start with the concept layer plus "any variable as filter, chart or transition", since domains and the rule language both build on it. Building it is structural, so we should agree the design before anything is dispatched.