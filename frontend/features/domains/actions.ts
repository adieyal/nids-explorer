"use server";
// Domain mutations: each calls the Python API, then revalidates the person
// route that shows domains. The API's 400, 404 and 409 messages come back as
// `error` so the editor can show them in place.
import { revalidatePath } from "next/cache";
import { z } from "zod";
import { domainEntrySchema, type DomainEntry } from "@/lib/api";
import { BackendError, backendSend } from "@/lib/backend";

export type DomainResult =
  | { ok: true; domain: DomainEntry }
  | { ok: false; error: string };
export type DeleteResult = { ok: true } | { ok: false; error: string };

const text = z.string();
const keys = z.array(z.string());
const domainPath = (id: string) => `/domains/${encodeURIComponent(text.parse(id))}`;

async function send<T>(
  request: () => Promise<T>,
): Promise<{ ok: true; value: T } | { ok: false; error: string }> {
  try {
    const value = await request();
    revalidatePath("/people/[pid]", "page");
    return { ok: true, value };
  } catch (error) {
    if (error instanceof BackendError) return { ok: false, error: error.message };
    throw error;
  }
}

async function domainResult(
  request: () => Promise<DomainEntry>,
): Promise<DomainResult> {
  const result = await send(request);
  return result.ok ? { ok: true, domain: result.value } : result;
}

export async function createDomain(
  name: string,
  concepts: string[],
): Promise<DomainResult> {
  const body = { name: text.parse(name), concepts: keys.parse(concepts) };
  return domainResult(() =>
    backendSend("/domains", "POST", body, domainEntrySchema),
  );
}

export async function duplicateDomain(
  id: string,
  name: string,
): Promise<DomainResult> {
  const body = { name: text.parse(name), duplicate_of: text.parse(id) };
  return domainResult(() =>
    backendSend("/domains", "POST", body, domainEntrySchema),
  );
}

export async function renameDomain(
  id: string,
  name: string,
): Promise<DomainResult> {
  const body = { name: text.parse(name) };
  return domainResult(() =>
    backendSend(domainPath(id), "PUT", body, domainEntrySchema),
  );
}

// Replaces the domain's concepts: adding, removing and reordering all send
// the whole list.
export async function setDomainConcepts(
  id: string,
  concepts: string[],
): Promise<DomainResult> {
  const body = { concepts: keys.parse(concepts) };
  return domainResult(() =>
    backendSend(domainPath(id), "PUT", body, domainEntrySchema),
  );
}

export async function deleteDomain(id: string): Promise<DeleteResult> {
  const result = await send(() =>
    backendSend(domainPath(id), "DELETE", undefined, z.undefined()),
  );
  return result.ok ? { ok: true } : result;
}
