import { describe, expect, it } from "vitest";
import { BackendError } from "@/lib/backend";
import {
  cohortDetailSchema,
  cohortProblem,
  cohortSummarySchema,
  membersSchema,
  versionsSchema,
} from "./api";

// The JSON shapes of docs/design/phase4.md §7.1–7.3.
const summary = {
  id: "3f2a9c01b7d84e6fa1c2d3e4f5a6b7c8",
  name: "Employed teens",
  kind: "dynamic",
  version: 3,
  wave: 2,
  updated: "2026-11-13T09:12:44Z",
  status: "ok",
  count: null,
};

describe("cohort schemas", () => {
  it("parses a summary", () => {
    expect(cohortSummarySchema.parse(summary)).toEqual(summary);
  });

  it("parses a dynamic detail with its filters and no origin", () => {
    const detail = {
      ...summary,
      count: 412,
      created: "2026-11-12T08:00:00Z",
      issues: [],
      warnings: [{ concept: "age", message: "Age is derived in wave 2." }],
      filters: ["age:13..19", "employment_status:employed"],
      origin: null,
    };
    expect(cohortDetailSchema.parse(detail).filters).toEqual(detail.filters);
  });

  it("parses snapshots from a definition and from a set operation", () => {
    const base = {
      ...summary,
      kind: "snapshot",
      version: 1,
      count: 88,
      created: "2026-11-12T08:00:00Z",
      issues: [],
      warnings: [],
      filters: null,
    };
    const definition = cohortDetailSchema.parse({
      ...base,
      origin: {
        kind: "definition",
        wave: 2,
        filters: ["gender:female"],
        source: { id: "a", name: "Women", version: 2, deleted: false },
      },
    });
    expect(definition.origin?.kind).toBe("definition");
    const set = cohortDetailSchema.parse({
      ...base,
      origin: {
        kind: "set",
        operation: "difference",
        operands: [
          { id: "a", name: "A", version: 1, deleted: false },
          { id: "b", name: "B", version: 4, deleted: true },
        ],
      },
    });
    expect(set.origin?.kind === "set" && set.origin.operands[1].deleted).toBe(true);
  });

  it("parses an invalid cohort: no count, its issues, unreadable filters", () => {
    const invalid = cohortDetailSchema.parse({
      ...summary,
      status: "invalid",
      created: "2026-11-12T08:00:00Z",
      issues: [{ concept: null, message: "This cohort's rule was saved in a format this version cannot read." }],
      warnings: [],
      filters: null,
      origin: null,
    });
    expect(invalid.count).toBeNull();
  });

  it("parses versions newest first", () => {
    const { versions } = versionsSchema.parse({
      versions: [
        { version: 3, wave: 2, filters: ["age:13..19"], change: "restored", from_version: 1, created: "c" },
        { version: 2, wave: 2, filters: [], change: "edited", from_version: null, created: "b" },
        { version: 1, wave: 2, filters: null, change: "imported", from_version: null, created: "a" },
      ],
    });
    expect(versions.map((entry) => entry.version)).toEqual([3, 2, 1]);
  });

  it("parses a members page and a count-only answer", () => {
    const page = membersSchema.parse({
      cohort: { id: "3f2a", name: "Employed teens", kind: "dynamic", version: 3 },
      wave: 2,
      total: 1234,
      without_record: 37,
      page: 1,
      pages: 25,
      size: 50,
      columns: ["pid", "age", "gender", "education", "employment", "hhid", "outcome", "household_size", "household_income"],
      rows: [[301234, 17, "Female", "Grade 10", "Not economically active", 100245, "Successfully interviewed", 5, 3200.0]],
    });
    expect(page.rows[0][0]).toBe(301234);
    const count = membersSchema.parse({ ...page, cohort: null, without_record: 0, pages: 0, size: 0, rows: [] });
    expect(count.pages).toBe(0);
  });
});

describe("cohortProblem", () => {
  it("reads a missing cohort (404) and an invalid one (409)", () => {
    expect(
      cohortProblem(new BackendError(404, "No cohort.", [], "cohort_not_found", "dead")),
    ).toEqual({ code: "cohort_not_found", message: "No cohort.", id: "dead" });
    const ref = { id: "a", name: "A", kind: "dynamic" as const, version: 2 };
    const issues = [{ concept: "gone", message: "Unknown concept gone." }];
    expect(
      cohortProblem(new BackendError(409, "Invalid.", issues, "cohort_invalid", ref)),
    ).toEqual({ code: "cohort_invalid", message: "Invalid.", cohort: ref, issues });
  });

  it("ignores other errors", () => {
    expect(cohortProblem(new BackendError(400, "Bad filter."))).toBeNull();
    expect(cohortProblem(new BackendError(409, "Stale.", [], "cohort_stale"))).toBeNull();
    expect(cohortProblem(new Error("boom"))).toBeNull();
  });
});
