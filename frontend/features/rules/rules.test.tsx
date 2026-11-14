// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import examples from "../../../tests/fixtures/phase5/rules_api.json";
import { expectedAt, tokenize } from "@/features/language";
import { formatNumber } from "@/ui";
import { definitionCheckSchema, ruleCheckSchema, savedConceptSchema, type RuleCheck } from "./api";
import { codecCompletions } from "./completions";
import { checkedQuery, ruleText } from "./params";
import { RuleCheckPanel, lineColumn } from "./components/RuleCheckPanel";
import { CHECK_DELAY_MS, RuleEditor } from "./components/RuleEditor";

const ok = ruleCheckSchema.parse(examples.rule_check_ok),
  failed = ruleCheckSchema.parse(examples.rule_check_error);

describe("the §8 payloads", () => {
  it("parse with the Zod schemas", () => {
    expect(ok.count).toBe(308);
    expect(failed.errors[0]).toEqual({
      message: "no concept is called 'mariatl_status'",
      concept: "mariatl_status",
      start: 20,
      end: 34,
    });
    expect(definitionCheckSchema.parse(examples.concept_check_ok).unit).toBe("per month per resident");
    expect(savedConceptSchema.parse(examples.concept_detail).key).toBe("my.teen_worker");
  });

  it("reject a check answer with a missing field", () => {
    const { population: _, ...partial } = examples.rule_check_ok;
    expect(ruleCheckSchema.safeParse(partial).success).toBe(false);
  });
});

describe("highlighting tokens", () => {
  it("split reserved words, names, atoms, numbers and unclosed strings", () => {
    const text = 'age in 13..19 and gender:female or "x';
    expect(tokenize(text).map((token) => [token.kind, text.slice(token.start, token.end)])).toEqual([
      ["name", "age"],
      ["keyword", "in"],
      ["number", "13"],
      ["symbol", ".."],
      ["number", "19"],
      ["keyword", "and"],
      ["atom", "gender:female"],
      ["keyword", "or"],
      ["bad", '"x'],
    ]);
  });
});

describe("codec completions", () => {
  const labels = (text: string) => {
    const expectation = expectedAt(text, text.length);
    return codecCompletions(expectation, text.slice(expectation.replace.start)).map(
      (option) => option.label,
    );
  };

  it("filter keywords by the typed prefix", () => {
    expect(labels("age in 13..19 a")).toEqual(["and"]);
    expect(labels("age in 13..19 o")).toEqual(["or"]);
    expect(labels("age in 13..19 ")).toEqual(expect.arrayContaining(["and", "or"]));
  });

  it("filter every kind by the prefix", () => {
    const expectation = {
      replace: { start: 0, end: 2 },
      options: [
        { kind: "keyword" as const, words: ["not", "exists", "every"] },
        { kind: "variable" as const, names: ["a", "ex"] },
        { kind: "function" as const, names: ["abs"] },
      ],
    };
    expect(codecCompletions(expectation, "ex").map((option) => option.label)).toEqual([
      "exists",
      "ex",
    ]);
  });
});

describe("completions for relational rules", () => {
  const labels = (text: string, mode: "rule" | "definition" = "rule") => {
    const expectation = expectedAt(text, text.length, mode);
    return codecCompletions(expectation, text.slice(expectation.replace.start)).map(
      (option) => option.label,
    );
  };

  it("offer a relative as a prefix, and moved as a function", () => {
    const expectation = expectedAt("mo", 2),
      options = codecCompletions(expectation, "mo");
    expect(options.map((option) => option.label)).toEqual(["mother", "moved"]);
    expect(options.map((option) => option.apply)).toEqual(["mother.", "moved("]);
    expect(labels("pa")).toEqual(["partner"]);
    expect(labels("fa")).toEqual(["father"]);
  });

  it("offer resident_overlap as a function", () => {
    expect(labels("res")).toEqual(["resident_overlap"]);
  });

  it("offer household inside resident_overlap(", () => {
    expect(labels("resident_overlap(")).toEqual(["household"]);
    expect(labels("resident_overlap(household@1, ")).toEqual(["household"]);
  });

  it("offer household waves inside moved( and household@", () => {
    expect(labels("moved(1, ")).toEqual(["1", "2", "3", "4", "view"]);
    expect(labels("resident_overlap(household@")).toEqual(["1", "2", "3", "4", "view"]);
  });

  it("offer previous as a wave in a definition only", () => {
    expect(labels("marital_status@", "definition")).toContain("previous");
    expect(labels("marital_status@")).not.toContain("previous");
    expect(labels("moved(", "definition")).toContain("previous");
  });

  it("offer the no_relative reason", () => {
    expect(labels("mother.age is missing(")).toContain("no_relative");
    expect(
      codecCompletions(expectedAt("mother.age is missing(", 22), "").find(
        (option) => option.label === "no_relative",
      )?.detail,
    ).toBe("no linked relative");
  });
});

describe("RuleCheckPanel", () => {
  const panel = (result: RuleCheck, text: string, cohort: string | null = null) =>
    renderToStaticMarkup(<RuleCheckPanel result={result} text={text} wave={1} cohort={cohort} />);

  it("says how many of the wave's people match and how long it took", () => {
    const markup = panel(ok, examples.rule_check_request.text);
    expect(markup).toContain(`${formatNumber(308)} of ${formatNumber(31141)} people in wave 1`);
    expect(markup).toContain("Checked in 87 ms");
    expect(markup).toContain("<summary>SQL</summary>");
  });

  it("lists errors with their line and column, and no count or SQL", () => {
    const markup = panel(failed, "exists waves a < b: mariatl_status@a = married");
    expect(markup).toContain("1:21");
    expect(markup).toContain("no concept is called &#x27;mariatl_status&#x27;");
    expect(markup).not.toContain("people in wave");
    expect(markup).not.toContain("SQL");
  });

  it("counts lines and code point columns from 1", () => {
    expect(lineColumn("age > 3\nand x = y", 12)).toBe("2:5");
    expect(lineColumn("é = x", 2)).toBe("1:3");
  });
});

describe("the rules page URL", () => {
  it("replaces f with the compact texts once the rule checks", () => {
    const search = new URLSearchParams("wave=1&cohort=c1&f=age:13..19&f=gender:female");
    expect(checkedQuery(search, ok)?.toString()).toBe(
      new URLSearchParams({ wave: "1", cohort: "c1", f: ok.filters![0] }).toString(),
    );
    expect(checkedQuery(search, failed)).toBeNull();
  });

  it("opens the URL's rule as readable text", () => {
    expect(ruleText([])).toBe("");
    expect(ruleText(["gender:female", "age:13..19"])).toBe("gender = female and age in 13..19");
    expect(ruleText(["!age:..17"])).toBe("age > 17");
    expect(ruleText(["age:13..", "x:("])).toBe("(age:13..) and (x:()");
  });
});

describe("RuleEditor", () => {
  let root: Root, host: HTMLDivElement;
  const fetched: { body: { text: string }; signal: AbortSignal }[] = [];
  const onCheck = vi.fn();
  const render = (value: string) =>
    act(() =>
      root.render(
        <RuleEditor
          value={value}
          mode="rule"
          wave={1}
          cohort={null}
          onChange={() => undefined}
          onCheck={onCheck}
        />,
      ),
    );

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    fetched.length = 0;
    onCheck.mockClear();
    vi.stubGlobal(
      "fetch",
      vi.fn((_: string, init: RequestInit) => {
        fetched.push({ body: JSON.parse(String(init.body)), signal: init.signal! });
        return Promise.resolve(new Response(JSON.stringify(examples.rule_check_ok)));
      }),
    );
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("checks the text a delay after the last change, aborting the request before", async () => {
    render("age in 13..19");
    await act(async () => vi.advanceTimersByTime(CHECK_DELAY_MS - 1));
    render("age in 13..20");
    await act(async () => vi.advanceTimersByTime(CHECK_DELAY_MS - 1));
    expect(fetched).toHaveLength(0);
    await act(async () => vi.advanceTimersByTime(1));
    expect(fetched.map((call) => call.body.text)).toEqual(["age in 13..20"]);
    expect(onCheck).toHaveBeenLastCalledWith(ok);

    render("age in 13..21");
    expect(fetched[0].signal.aborted).toBe(true);
    expect(onCheck).toHaveBeenLastCalledWith(null);
  });

  it("does not check text that doesn't parse", async () => {
    render("age >= ");
    await act(async () => vi.advanceTimersByTime(CHECK_DELAY_MS * 2));
    expect(fetched).toHaveLength(0);
    expect(onCheck).toHaveBeenLastCalledWith(null);
  });
});
