import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import { BackendError, backendJson } from "./backend";

function answer(status: number, body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  );
}

async function failure(): Promise<BackendError> {
  try {
    await backendJson("/anything", z.unknown());
  } catch (error) {
    if (error instanceof BackendError) return error;
    throw error;
  }
  throw new Error("expected a BackendError");
}

afterEach(() => vi.unstubAllGlobals());

describe("the error envelope", () => {
  it("reads code, issues and the cohort reference (§7)", async () => {
    const cohort = { id: "a1", name: "Teens", kind: "dynamic", version: 2 };
    answer(409, {
      error: {
        status: 409,
        code: "cohort_invalid",
        message: "The cohort 'Teens' has an invalid rule.",
        issues: [{ concept: "gone", message: "No concept is called gone." }],
        cohort,
      },
    });
    const error = await failure();
    expect([error.status, error.code, error.cohort]).toEqual([409, "cohort_invalid", cohort]);
    expect(error.issues).toEqual([{ concept: "gone", message: "No concept is called gone." }]);
  });

  it("reads a missing cohort's id", async () => {
    answer(404, { error: { status: 404, code: "cohort_not_found", message: "No cohort.", cohort: "dead" } });
    const error = await failure();
    expect([error.code, error.cohort]).toEqual(["cohort_not_found", "dead"]);
  });

  it("still reads filter issues beside the error, with no code", async () => {
    answer(400, {
      error: { status: 400, message: "Bad filter." },
      issues: [{ concept: "age", message: "Bad range." }],
    });
    const error = await failure();
    expect([error.code, error.cohort, error.issues.length]).toEqual([null, null, 1]);
  });
});
