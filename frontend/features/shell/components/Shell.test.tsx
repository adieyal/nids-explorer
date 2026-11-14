import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Shell } from "./Shell";

// The URL the mocked router reports.
const url = { pathname: "/", search: new URLSearchParams() };

vi.mock("next/navigation", () => ({
  usePathname: () => url.pathname,
  useSearchParams: () => url.search,
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
}));
vi.mock("@/lib/actions", () => ({ refresh: async () => undefined }));

// Every internal link the shell renders, as a URL.
function links() {
  const html = renderToStaticMarkup(
    <Shell cohortPanel={null}>
      <p>page</p>
    </Shell>,
  );
  return [...html.matchAll(/href="(\/[^"]*)"/g)].map(
    ([, target]) => new URL(target.replaceAll("&amp;", "&"), "http://app"),
  );
}

describe("the shell's links", () => {
  beforeEach(() => {
    url.search = new URLSearchParams("cohort=c1&vs=c2&wave=2&f=age:20..30&page=3");
  });

  it.each(["/", "/cohort", "/attrition", "/quality", "/variables", "/concepts", "/concepts/age", "/people/301047", "/households/2/103006", "/cohorts"])(
    "keep the cohort and the comparison on %s",
    (pathname) => {
      url.pathname = pathname;
      const targets = links();
      expect(targets.map((t) => t.pathname)).toEqual(
        expect.arrayContaining(["/", "/cohort", "/variables", "/concepts", "/cohorts"]),
      );
      for (const target of targets) {
        expect(target.searchParams.get("cohort"), target.href).toBe("c1");
        expect(target.searchParams.get("vs"), target.href).toBe("c2");
      }
    },
  );

  it("carry the selection on scoped pages and only the scope on concepts", () => {
    url.pathname = "/";
    const overview = links().find((t) => t.pathname === "/cohort");
    expect(overview?.search).toBe("?wave=2&cohort=c1&vs=c2&f=age%3A20..30");
    url.pathname = "/concepts";
    const fromConcepts = links().find((t) => t.pathname === "/cohort");
    expect(fromConcepts?.search).toBe("?cohort=c1&vs=c2");
  });

  it("carry nothing for the entire dataset", () => {
    url.pathname = "/variables";
    url.search = new URLSearchParams();
    for (const target of links()) {
      expect(target.searchParams.has("cohort")).toBe(false);
      expect(target.searchParams.has("vs")).toBe(false);
    }
  });
});
