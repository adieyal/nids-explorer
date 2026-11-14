import { z } from "zod";
import { waveSchema } from "@/lib/api";
import { backendJson } from "@/lib/backend";

// `GET /people/<pid>/relatives` (docs/design/phase6.md §11.1): the person's
// mother, father and partner in each wave in which the person has a record.
// The §11.1 example, tests/fixtures/phase6/relatives.json, parses with this.

export const RELATIONS = ["mother", "father", "partner"] as const;
export const CORESIDENCE = [
  "co_resident",
  "in_other_household",
  "absent",
  "deceased",
  "no_partner",
] as const;

const relativeSchema = z
  .object({
    relation: z.enum(RELATIONS),
    // Set only when the relative has a person page.
    pid: z.number().int().nullable(),
    // The relative's resident household in the wave.
    hhid: z.number().int().nullable(),
    // Null exactly when `missing` says why.
    status: z.enum(CORESIDENCE).nullable(),
    missing: z.enum(["no_record", "missing_code"]).optional(),
    // The field the relative was read from.
    source: z.string(),
  })
  .refine((entry) => (entry.status === null) === (entry.missing !== undefined), {
    message: "A relative has a status or a missing reason, never both or neither.",
  });

export const relativesSchema = z.object({
  pid: z.number().int(),
  waves: z.array(
    z.object({
      wave: waveSchema,
      // The person's resident household, if any.
      hhid: z.number().int().nullable(),
      // A relation with neither an ID nor a roster code is left out.
      relatives: z.array(relativeSchema),
    }),
  ),
});

export type Relation = (typeof RELATIONS)[number];
export type Relatives = z.infer<typeof relativesSchema>;

export function loadRelatives(pid: string): Promise<Relatives> {
  return backendJson(`/people/${encodeURIComponent(pid)}/relatives`, relativesSchema, {
    cache: "no-store",
  });
}
