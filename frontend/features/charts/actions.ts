"use server";
import { z } from "zod";
import { loadChart, type ChartResult } from "./api";

// An edited chart, fetched on the server. `selection` is the displayed view's
// wave, canonical `f=` filters and cohort scope.
export async function chartData(
  selection: string,
  text: string,
): Promise<ChartResult> {
  return loadChart(new URLSearchParams(z.string().parse(selection)), z.string().parse(text));
}
