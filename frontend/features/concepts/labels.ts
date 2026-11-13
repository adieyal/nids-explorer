import type { Concept } from "./api";

export const KIND_LABELS: Record<Concept["kind"], string> = {
  category: "Category",
  number: "Number",
  money: "Money",
};

export const ENTITY_LABELS: Record<Concept["entity"], string> = {
  person: "Person",
  household: "Household",
};

export const WAVES = [1, 2, 3, 4] as const;
