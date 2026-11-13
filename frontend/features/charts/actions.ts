"use server";
import { headers } from "next/headers";
import { z } from "zod";
import { loadChart, type ChartResult } from "./api";

// An edited chart, fetched on the server with the browser's cookie.
// `selection` is the displayed view's wave and canonical `f=` filters.
export async function chartData(
  selection: string,
  text: string,
): Promise<ChartResult> {
  const cookie = (await headers()).get("cookie") ?? "";
  return loadChart(
    new URLSearchParams(z.string().parse(selection)),
    z.string().parse(text),
    cookie,
  );
}
