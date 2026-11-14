import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Issue } from "@/lib/api";
import { FilterChips } from "./FilterChips";

// The URL the mocked router reports.
const url = { search: new URLSearchParams() };

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useSearchParams: () => url.search,
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
}));
vi.mock("@/features/shell", () => ({ useNavigate: () => () => undefined }));

const html = (issues: Issue[]) =>
  renderToStaticMarkup(
    <FilterChips
      concepts={[]}
      predicate={{ filters: ["nope:1..2"], warnings: [] }}
      current
      issues={issues}
      wave={4}
    />,
  );
const times = (markup: string, text: string) => markup.split(text).length - 1;

describe("the filter chips' issues", () => {
  it("list an issue about a concept a chip names once, under that chip", () => {
    url.search = new URLSearchParams("f=nope:1..2");
    const markup = html([{ concept: "nope", message: "unknown concept nope" }]);
    expect(times(markup, "unknown concept nope")).toBe(1);
    expect(markup).not.toContain("<strong>nope: </strong>");
  });

  it("list an issue that names no concept once, above the chips", () => {
    url.search = new URLSearchParams("f=nope:1..2");
    expect(times(html([{ concept: null, message: "bad filter" }]), "bad filter")).toBe(1);
  });

  it("list an issue about a concept no chip names once, above the chips", () => {
    url.search = new URLSearchParams("f=nope:1..2");
    const markup = html([{ concept: "gone", message: "unknown concept gone" }]);
    expect(times(markup, "unknown concept gone")).toBe(1);
    expect(markup).toContain("<strong>gone: </strong>");
  });
});
