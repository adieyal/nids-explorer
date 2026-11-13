import { NextResponse, type NextRequest } from "next/server";

const BACKEND_URL = process.env.NIDS_BACKEND_URL ?? "http://127.0.0.1:8767";

// A page URL with `cohort_id=` activates that saved cohort and remembers it in
// the `nids_cohort` cookie (an empty value clears it), as the API does for its
// own requests. Pages now fetch on the server, where the API's Set-Cookie would
// not reach the browser, so the API's answer for the session is applied here:
// to the browser, and to this request's cookies, which the page forwards. An
// unknown cohort leaves the cookie alone; the page then answers 404.
export async function proxy(request: NextRequest) {
  const response = await fetch(
    new URL(`/session${request.nextUrl.search}`, BACKEND_URL),
    {
      headers: {
        Accept: "application/json",
        Cookie: request.headers.get("cookie") ?? "",
      },
      cache: "no-store",
    },
  );
  if (!response.ok) return NextResponse.next();
  const identifier = request.nextUrl.searchParams.get("cohort_id") ?? "";
  if (identifier) request.cookies.set("nids_cohort", identifier);
  else request.cookies.delete("nids_cohort");
  const next = NextResponse.next({ request: { headers: request.headers } });
  for (const cookie of response.headers.getSetCookie())
    next.headers.append("Set-Cookie", cookie);
  return next;
}

export const config = {
  matcher: [
    {
      source: "/((?!api/|_next/).*)",
      has: [{ type: "query", key: "cohort_id" }],
      // A prefetch (a link in view) must not activate the cohort.
      missing: [{ type: "header", key: "next-router-prefetch" }],
    },
  ],
};
