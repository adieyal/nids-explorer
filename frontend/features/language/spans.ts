// Positions in rule text and the syntax errors (docs/design/phase5.md §1.6),
// mirroring explorer/modules/language/domain/spans.py.

// Rule text that cannot be parsed; `text.slice(start, end)` is the offending
// part, in UTF-16 offsets.
export class RuleSyntaxError extends Error {
  constructor(
    readonly text: string,
    readonly start: number,
    readonly end: number,
    readonly reason: string,
  ) {
    super(`${quoted(text)}: ${reason}`);
    this.name = "RuleSyntaxError";
  }
}

// A URL filter (`f=` value) that cannot be parsed; `fragment` is the offending
// text within `text`.
export class FilterSyntaxError extends RuleSyntaxError {
  constructor(text: string, start: number, end: number, reason: string) {
    super(text, start, end, reason);
    this.name = "FilterSyntaxError";
    this.message = `filter ${quoted(text)}: ${reason}`;
  }

  get fragment(): string {
    return this.text.slice(this.start, this.end);
  }
}

// A string as Python's `repr` writes it, which the shared error messages use.
export function quoted(text: string): string {
  const quote = text.includes("'") && !text.includes('"') ? '"' : "'";
  let written = "";
  for (const character of text) {
    const code = character.codePointAt(0) ?? 0;
    if (character === "\\" || character === quote) written += `\\${character}`;
    else if (character === "\n") written += "\\n";
    else if (character === "\r") written += "\\r";
    else if (character === "\t") written += "\\t";
    else if (code < 0x20 || code === 0x7f)
      written += `\\x${code.toString(16).padStart(2, "0")}`;
    else written += character;
  }
  return `${quote}${written}${quote}`;
}

// The code point offset (a Python string index, as server diagnostics give)
// of a UTF-16 offset in `text`.
export function codePointOffset(text: string, utf16: number): number {
  return [...text.slice(0, utf16)].length;
}

// The UTF-16 offset of a code point offset in `text`.
export function utf16Offset(text: string, codePoint: number): number {
  return [...text].slice(0, codePoint).join("").length;
}
