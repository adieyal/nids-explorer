---
last_updated: 2026-11-13
status: agreed 2026-11-13 (design agent, autonomous delivery)
---

# Phase 5 design: rule language, temporal rules, derived concepts

This is the build contract for phase 5 of `docs/EXPLORER_PLAN.md`. Implementation PRs build in parallel from the contracts here: node types, grammar, JSON documents, ports, payloads and the shared fixture. If a contract has to change, change it in this file first; don't patch it in a running PR.

Read alongside: `docs/ARCHITECTURE.md`, ADR 0004 (three-valued predicates), ADR 0008 (`f=` grammar and documents), ADR 0009 (cohorts), and the new ADRs 0012–0015.

## Decisions at a glance

| # | Question | Decision | Record |
|---|---|---|---|
| 1 | Custom syntax or a subset of an existing language | Custom, small and word-based. SQL, CEL and Python expressions all carry semantics users would assume (two-valued `NOT IN`, list macros, arbitrary code) and none has wave references, wave quantifiers or missing reasons | ADR 0012 |
| 2 | Relation to `f=` | One grammar with two writing styles. `f=` is the **compact style**: every valid `f=` value is a valid rule with the same tree, and the compact formatter writes today's canonical `f=` text for every level 1 and compound predicate. Temporal nodes have a compact spelling too, so URLs can carry any rule | ADR 0012 |
| 3 | One parser or two | One rule parser per language (Python, TypeScript). It replaces the phase 4 `f=` expression parser; the condition atom (`concept:expr@wave`) keeps today's scanner. Both run one shared fixture, including error messages and positions | ADR 0012 |
| 4 | Storage and names | Rules are stored where they are used, as JSON documents (ADR 0008): dynamic cohort versions (named by the cohort) and derived concepts (named by a `my.` key). There is no standalone saved-rule entity and no `cohort x = …` statement form. A flag concept is the reusable named rule. Phase 6 adds parameterised `define` | ADR 0012 |
| 5 | Temporal nodes | `Exists` and `Every` bind wave variables (at most 3 per quantifier) with order constraints `<`, `<=` and `->` (next wave). Wave references gain `WaveVar` and `ObservedWave` (`@first`, `@last`). `in every wave`, `in any wave` and `in N consecutive waves` are sugar | ADR 0013 |
| 6 | Unknowns in quantifiers | Exists is the Kleene OR over assignments, Every the Kleene AND. A wave with no record gives missing values, so its conditions are UNKNOWN; a gap therefore never makes a condition TRUE and never counts as a change. Empty domains: Exists FALSE, Every TRUE (with a warning) | ADR 0013 |
| 7 | Comparing two readings | New condition `Compare(left, relation, right)` over value expressions: `marital_status@a != marital_status@b`, `household_income@b > household_income@a * 1.5`. UNKNOWN when any reading is missing | ADR 0013 |
| 8 | Compilation | The domain **grounds** quantifiers into And/Or over fixed waves; the existing one-CTE-per-reading compiler runs the result. `@first`/`@last` compile to a CASE over the four per-wave readings. Caps: 32 distinct readings and 256 ground conditions | ADR 0013 |
| 9 | Materialised long table | Not built. Measured: typical temporal rules 70–130 ms, heavy ones 0.26–0.5 s on 31k–53k people; a long table costs ~1 s per 5 concepts to build and doesn't cover 3,000+ automatic concepts | ADR 0013, §3.3 |
| 10 | Derived concepts | Four definition forms: **formula** (arithmetic and `min`/`max`/`abs`/`round` over number and money concepts, plus resident-member aggregates for household concepts), **flag** (a predicate → `yes`/`no`), **recode** (category → coarser category), **bins** (number → category). Kind, unit, entity and waves are inferred | ADR 0014 |
| 11 | Missing values in derived concepts | Formulas, recodes and bins pass on the input's reason; division by zero and values outside every bin are `out_of_range`; dropped states are `unmapped`. A flag that is UNKNOWN and an aggregate with any missing member input get a new reason, `incomplete` | ADR 0014 |
| 12 | Where derived concepts live | User concepts in sqlite (`user_concept`), keyed `my.<name>`, edited in place with a store revision; curated derived concepts in `concepts.toml` with a `definition` field. The concepts module serves both through `get_concept`/`plan`, so they work anywhere a concept does | ADR 0014 |
| 13 | Raw SQL escape hatch | **Rejected.** The read-only connection is not a sandbox: `read_csv`, `glob`, `COPY … TO` and `INSTALL` all run on it (measured). It can be locked down, but raw SQL also bypasses three-valued logic and concept harmonisation and makes stored cohorts opaque. "Show SQL" gives a runnable query instead | ADR 0015 |
| 14 | Module ownership | New module **`language`**: the syntax tree, text syntax, documents, grounding, static checks and the reference evaluator, all pure. `rules` keeps selecting people; `concepts` gains derived and user concepts; `cohorts` is unchanged. A new module is needed because derived concepts embed predicates, and `rules` already imports `concepts` | ADR 0012, §7 |
| 15 | Editor | CodeMirror 6 client leaf. Client-side parse for instant syntax errors and autocomplete context; `POST /rules/check` (debounced 300 ms, cancellable, 5 s budget) for validation, live count and SQL. Save as cohort uses the existing `POST /cohorts`; save as derived concept uses `POST /concepts` | §8, §9 |

---

## 1. The rule language

### 1.1 One grammar, two styles

The rule language is a superset of the phase 4 `f=` expression grammar:

- **compact style** (URLs, `filters` in API bodies): symbolic operators `|`, `;`, `!`, condition atoms `concept:expr@wave`, no optional spaces;
- **readable style** (the editor, stored rules shown as text): words `and`, `or`, `not`, readable conditions, spaces and line breaks.

Both styles may be mixed in one text, because they are one grammar: `age in 13..19 and employment_status:employed@2` is valid. The two formatters each produce one canonical text, and parsing either canonical text gives the same tree.

**Compatibility guarantee.** Every case in the `valid` and `compound` sections of `tests/fixtures/filter_syntax_cases.json` parses to the same tree, and the compact formatter writes its canonical text. Every `invalid` and `compound_invalid` case still fails with the same fragment, except two that contain spaces, which now end the condition atom:

| text | old fragment | new fragment, message |
|---|---|---|
| `age:13 ..19` | `13 ` | `..19`, "expected 'and', 'or' or the end of the rule, found '..19'" (the atom `age:13` is complete) |
| `employment_status:employed inactive` | `employed inactive` | `inactive`, "expected 'and', 'or' or the end of the rule, found 'inactive'" |

P5-1 and P5-2 change those two fixture rows in the same commit as the parser.

### 1.2 Lexical rules

- **Whitespace** (space, tab, newline) separates tokens and is otherwise ignored. It ends a condition atom.
- **Identifiers:** `[a-z][a-z0-9_]*`, lowercase ASCII only.
- **Concept keys:** an identifier, optionally `.`-qualified once: `age`, `adult.a_marstt`, `my.income_per_capita`.
- **State keys:** an identifier, or an integer code `0 | -?[1-9][0-9]*` (automatic concepts).
- **Numbers:** `-?[0-9]+(\.[0-9]+)?`. A leading `-` belongs to the number only where a value is expected (unary minus applies to literals only; `-x` on a reading is an error: "negate a number only; write 0 - x").
- **Strings** (recode and bins labels only): double-quoted, escapes `\"` and `\\`, no newlines, at most 80 characters.
- **Condition atom:** a concept key **immediately** followed by `:` starts a compact atom. The atom runs to the first whitespace, `|`, `;`, `(` or `)`; a `(` directly after `:missing` opens the reason list and is consumed through the next `)` (phase 4's rule). The atom text then goes to the phase 4 condition parser, extended so that `@` may be followed by a wave number, a wave variable, `first` or `last`.
- **Reserved words** (never concept keys, variable names or state keys of curated or user concepts): `and or not in is missing exists every wave waves any consecutive first last view members where count sum mean min max abs round recode bins drop define true false`. The concepts validator rejects a curated key that is a reserved word; user keys always carry `my.`.
- **No comments.** The stored form is the document, so comments would be silently lost on save.

### 1.3 Grammar

The parser is a precedence-climbing parser over one expression grammar; a type pass then builds predicates and values and reports misplaced kinds ("expected a condition, found a number"). Lowest precedence first:

```ebnf
rule        = expression EOF ;
definition  = ( recode | bins | expression ) EOF ;      (* §5.1: a predicate is a flag, a value a formula *)

expression  = quantified | disjunction ;
quantified  = ( "exists" | "every" ) ( "wave" | "waves" ) binding ":" expression ;   (* body extends to the right *)
disjunction = conjunction { ( "or" | "|" ) conjunction } ;
conjunction = negation { ( "and" | ";" ) negation } ;
negation    = ( "not" | "!" ) negation | postfixed ;
postfixed   = primary [ "in" ( "every" "wave" | "any" "wave" | INT "consecutive" "waves" ) ] ;
primary     = "(" expression ")" | atom | test ;   (* a quantifier inside and/or/not needs parentheses *)

atom        = CONCEPT ":" ATOM_REST ;                   (* phase 4 condition, scanned as in §1.2 *)
test        = value ( "=" state
                    | "!=" state
                    | [ "not" ] "in" ( set | range )
                    | ( "<" | "<=" | ">" | ">=" ) value
                    | ( "=" | "!=" ) value
                    | "is" [ "not" ] "missing" [ "(" REASON { "," REASON } ")" ] ) ;
set         = "{" state { "," state } "}" ;
range       = [ NUMBER ] ".." [ "<" ] [ NUMBER ] ;      (* at least one bound *)

value       = term { ( "+" | "-" ) term } ;
term        = factor { ( "*" | "/" ) factor } ;
factor      = NUMBER | reading | call | aggregate | "(" value ")" ;
reading     = CONCEPT [ "@" waveref ] ;
waveref     = INT | VAR | "first" | "last" | "view" ;
call        = ( "min" | "max" ) "(" value "," value ")" | "abs" "(" value ")" | "round" "(" value "," INT ")" ;
aggregate   = "count" "(" "members" [ "where" expression ] ")"
            | ( "sum" | "mean" | "min" | "max" ) "(" "members" "," value ")" ;

binding     = chain { "," chain } ;
chain       = waveterm { ( "<" | "<=" | "->" ) waveterm } ;
waveterm    = VAR | INT | "view" ;

recode      = "recode" CONCEPT ":" group { group } [ "drop" set ] ;
group       = KEY [ STRING ] "=" set ;
bins        = "bins" CONCEPT ":" bin { bin } ;
bin         = KEY [ STRING ] "=" range ;
```

Resolution rules the grammar alone doesn't fix:

- **`=` and `!=` with a bare state on the right** (an identifier or an integer, no `@`, no operator) is a state test: `employment_status = employed` → `InStates`. A reading on the right must carry `@` (`marital_status@a != marital_status@b`), and anything with an operator is a value. So `household_size = 3` is `InStates(('3',))`, and validation answers "household_size is a number; write household_size in 3..3" (consistent with `f=`, where `household_size:3` is a state list).
- **A test whose left side is a bare reading and whose right side is a literal** becomes a level 1 condition: `x in {…}` / `x = s` → `InStates`; `x in a..b`, `x >= a`, `x <= b`, `x < b` → `InRange`; `x > b` → `Not(InRange(None, b, upper_inclusive=True))`, which is exact under Kleene logic (both are UNKNOWN when `x` is missing); `x != s` and `x not in {…}` → `Not(InStates)`; `x is missing(…)` → `IsMissing`; `x is not missing` → `Not(IsMissing)`. Every other test is a `Compare`.
- **`in` after a complete condition** followed by `every`, `any` or `INT consecutive` is the postfix sugar; otherwise `in` is a test.
- **Quantifier body** extends as far right as possible. A quantifier that is an operand of `and`, `or` or `not` must be parenthesised; the parser reports "put the exists … in parentheses to combine it" when it isn't, rather than guessing.
- **Inside binders** identifiers are variables, never atoms: in `exists waves a < b: …` the `b:` is the binder's end.
- **Aggregates** are allowed only in derived concept definitions (§5); in a rule they are a validation error ("save count(members …) as a derived concept and use it here").

### 1.4 Sugar and normalisation

The parser desugars and normalises; the formatter writes the explicit form.

| written | tree |
|---|---|
| `P in every wave` | `Every(('w',), (), P[view→w])` |
| `P in any wave` | `Exists(('w',), (), P[view→w])` |
| `P in 3 consecutive waves` | `Exists(('w1','w2','w3'), (w1 -> w2, w2 -> w3), And(P[view→w1], P[view→w2], P[view→w3]))` |

`P[view→w]` replaces every `ViewWave` reference in `P` with `WaveVar('w')`. The fresh name is the first of `w`, `w1`, `w2`, … (or `w1…wN` for consecutive) not already bound or used in `P`. `N` is 2–4.

Normalisation is phase 4's: a one-term group is that term; an `And` directly in an `And` (or `Or` in `Or`) is spliced; `!!x` is kept. A quantifier body is normalised the same way.

### 1.5 Formatting

`format_compact(predicate) -> str` and `format_readable(predicate) -> str`; `format_filters(and_) -> tuple[str, ...]` is unchanged in contract (one compact text per top-level conjunct).

| node | compact | readable |
|---|---|---|
| `InStates` | `marital_status:married,widowed@a` | `marital_status@a in {married, widowed}`; one state: `marital_status@a = married` |
| `InRange` | `age:13..19@2` | `age@2 in 13..19`, `age >= 18`, `age <= 17`, `age < 18`, `age in 20..<30` |
| `IsMissing` | `x:missing(no_record)` | `x is missing(no_record)`, `x is missing` |
| `Not(InStates((s,)))` | `!x:s` | `x != s`; several states: `x not in {s, t}` |
| `Not(InRange(None, b, True))` | `!x:..b` | `x > b` |
| `Not(IsMissing)` | `!x:missing` | `x is not missing` |
| `Not(other)` | `!(…)` / `!x` | `not (…)` / `not …` |
| `And`, `Or` | `a;b`, `a\|b` | `a and b`, `a or b` |
| `Exists` | `exists waves a<b:body` | `exists waves a < b: body` (`wave` when one variable) |
| `Every` | `every wave w:body` | `every wave w: body` |
| `Compare` | `household_income@b>household_income@a*1.5` | `household_income@b > household_income@a * 1.5` |
| wave refs | `@2`, `@a`, `@first`, `@last`; view: nothing | the same, on the reading |
| numbers | canonical (`format_number`) | the same |

- A compound inside a compound of the other kind, or under `not`, is parenthesised (phase 4 rule). A quantifier that is an operand of `and`, `or` or `not` is parenthesised. Arithmetic is parenthesised only where precedence requires it.
- Readable line breaking: when the one-line text exceeds 80 characters and the node is an `And` or `Or`, each operand goes on its own line with the operator leading (`and …`). A quantifier whose one-line text exceeds 80 characters puts its body on the next line, indented two spaces. Nested nodes stay on one line. The fixture pins the exact output.
- Formatting then parsing returns an equal tree in both styles.

### 1.6 Errors and positions

- `RuleSyntaxError(text, start, end, message)` replaces `FilterSyntaxError` in the parser; `FilterSyntaxError` remains as a subclass so callers that catch it keep working, with `fragment = text[start:end]`.
- Positions are offsets in Unicode code points (Python string indices). The TypeScript parser reports UTF-16 offsets; `features/language` exports `codePointOffset(text, utf16)` and its inverse to convert server diagnostics. Rule text outside strings is ASCII, so the two agree except after a non-ASCII label.
- `parse_rule(text) -> ParsedRule(predicate, spans)` where `spans: Mapping[Path, Span]` and `Path = tuple[int, ...]` (child indices: And/Or children `i`; Not child `0`; quantifier body `0`; Compare left `0`, right `1`; Arithmetic left `0`, right `1`; Call arguments `i`; aggregate `where`/`of` `0`). Desugared nodes take the span of the sugar text.
- Validation `Issue` gains `path: tuple[int, ...] | None`, so semantic errors ("no concept is called 'mariatl_status'") get a span through the parse result.
- Messages are shared: the fixture fixes the message text, and both parsers must produce it.

Examples (all in the fixture's `invalid` section):

| text | span | message |
|---|---|---|
| `age >= ` | 4–6 | "a value is missing after '>='" |
| `exists waves a < b marital_status@a = married` | 19–33 | "expected ':' after the waves, found 'marital_status'" |
| `exists wave a: x@a = s and exists wave b: y@b = t` | 27–49 | "put the exists … in parentheses to combine it" |
| `marital_status@q = married` | 15–16 | "wave variable 'q' is not bound by exists or every" (raised by validation with a path, not the parser) |
| `age in 19..13` | 7–13 | "age range minimum 19 is above maximum 13" (validation) |
| `x = -y` | 4–6 | "negate a number only; write 0 - x" |
| `(age > 3` | 0–8 | "'(age > 3' has no closing ')'" |

### 1.7 Room for phase 6

- **Calls.** An identifier followed by `(` is a call. Phase 5 knows `min`, `max`, `abs`, `round` and the aggregates; any other name is "unknown function 'moved'". Phase 6 adds relational functions (`moved(a, b)`, `lives_with(mother)`, `resident_overlap(household@a, household@b)`) as new call names and document kinds, bound to the same wave variables.
- **`define`** is reserved for phase 6's parameterised rule library (`define moved(a, b) = …`), with document kind `call` (`{"kind": "call", "rule": "moved", "waves": [AT, …]}`).
- **Household cohorts** (phase 6) reuse the grammar with household concepts; `members` is already a keyword.

### 1.8 Examples (fixture `expressions` section; abbreviated)

| text | compact canonical | readable canonical |
|---|---|---|
| `age in 13..19 and employment_status@2 = employed` | `age:13..19`, `employment_status:employed@2` | the input |
| `exists waves a < b: marital_status@a in {married, living_with_partner} and marital_status@b = divorced_separated` | `exists waves a<b:marital_status:married,living_with_partner@a;marital_status:divorced_separated@b` | the input, line-broken (>80) |
| `employment_status = employed in every wave` | `every wave w:employment_status:employed@w` | `every wave w: employment_status@w = employed` |
| `employment_status in {unemployed_strict, unemployed_discouraged} in 2 consecutive waves` | `exists waves w1->w2:employment_status:unemployed_strict,unemployed_discouraged@w1;employment_status:unemployed_strict,unemployed_discouraged@w2` | explicit form |
| `exists waves a -> b: employment_status@a != employment_status@b` | `exists waves a->b:employment_status@a!=employment_status@b` | the input |
| `marital_status@first = never_married and marital_status@last = married` | `marital_status:never_married@first`, `marital_status:married@last` | the input |
| `household_income@b > household_income@a * 1.5` (inside a quantifier) | `household_income@b>household_income@a*1.5` | the input |
| `age > 17` | `!age:..17` | `age > 17` |
| `gender:female;age:13..19` | `gender:female`, `age:13..19` | `gender = female and age in 13..19` |

Binder chains ascend left to right, so "after the cohort's wave" is `exists wave view < a: …`; `a > view` is a syntax error that suggests it. `employment_status = employed@2` is also an error ("a wave goes on the reading: employment_status@2 = employed"); the wave follows the concept in the readable style and the expression in the compact atom.

---

## 2. Temporal rules

### 2.1 Nodes (`explorer/modules/language/domain/tree.py`)

```python
@dataclass(frozen=True)
class WaveVar:
    name: str


class Observed(StrEnum):
    FIRST = 'first'
    LAST = 'last'


@dataclass(frozen=True)
class ObservedWave:
    """The earliest (FIRST) or latest (LAST) wave in which the reading's concept is observed for the person."""

    which: Observed


type WaveTerm = ViewWave | FixedWave | WaveVar  # binder terms
type WaveRef = WaveTerm | ObservedWave  # where a reading is taken


class Order(StrEnum):
    BEFORE = '<'
    NOT_AFTER = '<='
    NEXT = '->'  # right = left + 1


@dataclass(frozen=True)
class WaveOrder:
    left: WaveTerm
    order: Order
    right: WaveTerm


@dataclass(frozen=True)
class Exists:
    variables: tuple[str, ...]  # in binding order
    constraints: tuple[WaveOrder, ...]  # every adjacent pair of each chain
    body: Predicate


@dataclass(frozen=True)
class Every:
    variables: tuple[str, ...]
    constraints: tuple[WaveOrder, ...]
    body: Predicate


# Values
@dataclass(frozen=True)
class Reading:
    concept: str
    at: WaveRef


@dataclass(frozen=True)
class Number:
    value: float


class Operator(StrEnum):
    ADD = '+'
    SUBTRACT = '-'
    MULTIPLY = '*'
    DIVIDE = '/'


@dataclass(frozen=True)
class Arithmetic:
    operator: Operator
    left: Value
    right: Value


class Function(StrEnum):
    MIN = 'min'
    MAX = 'max'
    ABS = 'abs'
    ROUND = 'round'


@dataclass(frozen=True)
class Call:
    function: Function
    arguments: tuple[Value, ...]  # round: (value, Number(digits 0–6))


class Aggregate(StrEnum):
    COUNT = 'count'
    SUM = 'sum'
    MEAN = 'mean'
    MIN = 'min'
    MAX = 'max'


@dataclass(frozen=True)
class Members:
    """An aggregate over the household's resident members in the wave; derived concepts only (§5)."""

    aggregate: Aggregate
    where: Predicate | None  # COUNT only
    of: Value | None  # SUM, MEAN, MIN, MAX only


type Value = Reading | Number | Arithmetic | Call | Members


class Relation(StrEnum):
    EQUAL = '='
    NOT_EQUAL = '!='
    LESS = '<'
    AT_MOST = '<='
    GREATER = '>'
    AT_LEAST = '>='


@dataclass(frozen=True)
class Compare:
    left: Value
    relation: Relation
    right: Value


type Condition = InStates | InRange | IsMissing | Compare
type Quantifier = Exists | Every
type Predicate = And | Or | Not | Condition | Quantifier
```

`InStates`, `InRange`, `IsMissing`, `And`, `Or`, `Not`, `ViewWave` and `FixedWave` are unchanged; their `at` field widens to the new `WaveRef`. Helpers: `conditions(predicate)` (unchanged contract, now also descends into quantifier bodies), `concepts_read(predicate) -> frozenset[str]`, and `readings(predicate, view_wave)` (§4.1).

### 2.2 Semantics

All semantics extend ADR 0004 and are defined by the reference evaluator (§2.4).

- **Domain of a wave variable:** every survey wave, 1–4, whether or not the person has a record there. A wave with no record gives missing values (`no_record`), so conditions there are UNKNOWN.
- **Assignments:** the tuples of waves for the quantifier's variables that satisfy every constraint, with `ViewWave` in a constraint resolved to the view wave and outer variables to their current value. `a < b` is strict, `a <= b` allows equality, `a -> b` means `b = a + 1`.
- **Exists** is the Kleene OR of the body over the assignments: TRUE if any is TRUE, else UNKNOWN if any is UNKNOWN, else FALSE. No assignments: FALSE.
- **Every** is the Kleene AND: FALSE if any is FALSE, else UNKNOWN if any is UNKNOWN, else TRUE. No assignments: TRUE.
- De Morgan holds: `not exists … : P` equals `every … : not P` on every input.
- **Observed waves:** `x@first` is `x`'s value in the earliest wave whose value is not missing; if every wave is missing, it is wave 1's value (missing, with wave 1's reason). `x@last` is symmetric with wave 4. Only the reading's own concept decides which wave is observed.
- **Compare:** each side is evaluated to a number, a state key or missing. Missing on either side, or a division by zero, makes the comparison UNKNOWN. Category sides compare state keys with `=` and `!=` only.

**Gaps are never changes.** A comparison against a gap is UNKNOWN, never TRUE, so a missing wave can't satisfy "changed" or "became". Example: a person married in wave 1, with no record in wave 2, divorced or separated in wave 3 and in wave 4.

| rule | result | why |
|---|---|---|
| `exists waves a < b: marital_status@a = married and marital_status@b = divorced_separated` | TRUE | assignment (1, 3) |
| `exists waves a -> b: marital_status@a = married and marital_status@b = divorced_separated` | UNKNOWN | (1, 2) is TRUE and UNKNOWN; (2, 3) is UNKNOWN and TRUE; the others are FALSE |
| `exists waves a -> b: marital_status@a != marital_status@b` | UNKNOWN | the only candidate pairs touch wave 2 |
| `every wave w: marital_status@w = married` | FALSE | wave 3 |
| `marital_status@first = married and marital_status@last = divorced_separated` | TRUE | waves 1 and 4 |

`->` therefore means adjacent *survey* waves, and `<` means "at some later wave". People who join late are never TRUE under `every wave` unless the rule allows their gaps; the documented pattern is `every wave w: x@w = s or x@w is missing(no_record)` (plus `and x is not missing` at some wave if they must be observed). Validation warns when an `Every` body contains no `IsMissing` (§2.3).

### 2.3 Validation

Validation moves to `language/domain/checks.py` (`check(predicate, terms, missing_reasons) -> ValidationReport`), unchanged for existing nodes. `ConceptTerms` becomes `(key, kind: Kind, entity, unit, states, waves)`; `categorical` is replaced by `kind`. New errors:

- a wave variable used outside a quantifier that binds it; a variable bound twice (shadowing); a binder chain naming an unbound variable; more than 3 variables in one quantifier or 4 in one rule; quantifiers nested more than 2 deep;
- constraints that no view wave can satisfy (`a < a`, `4 < a`); `->` between two fixed waves that aren't adjacent;
- `Compare`: a category side compared with a number side; category sides of different concepts; a category side with `<`, `<=`, `>` or `>=`; arithmetic on a category reading; both sides constant; `round` digits outside 0–6;
- `Members` in a rule; `ObservedWave` in a binder; a `WaveVar` in a derived concept's definition (§5);
- the ground rule exceeds 256 conditions or 32 distinct readings for some view wave (computed by grounding for each wave 1–4; the message gives the count and the limit);
- the existing 64-condition cap counts the written rule, before grounding.

New warnings:

- a bound variable the body never reads;
- constraints that some view wave can't satisfy ("with view wave 4, nothing comes after it, so this exists is FALSE");
- an `Every` whose body has no `IsMissing`: "people with no record in some wave are not selected; add `or x@w is missing(no_record)` to allow gaps".

### 2.4 Reference evaluator

`language/domain/evaluation.py` (moved from `rules`) keeps its signature, `evaluate(predicate, view_wave, values) -> Truth`, and gains an internal environment for wave variables. It enumerates assignments in lexicographic order of `variables`, resolves `ObservedWave` from the four per-wave values, and evaluates `Compare` and values with Python floats. `round` rounds half away from zero (`Decimal.quantize(..., ROUND_HALF_UP)`), as DuckDB's `round` does. `values` must hold every reading `readings(predicate, view_wave)` returns.

### 2.5 JSON documents

Additive, per ADR 0008. Value nodes share the `kind` namespace with predicates; a value kind in a predicate position (or the reverse) is a `PredicateDocumentError`.

```json
{"kind": "exists", "variables": ["a", "b"],
 "constraints": [{"left": {"var": "a"}, "order": "<", "right": {"var": "b"}}], "body": P}
{"kind": "every", "variables": ["w"], "constraints": [], "body": P}
{"kind": "compare", "left": V, "relation": "!=", "right": V}

{"kind": "reading", "concept": "household_income", "at": AT}
{"kind": "number", "value": 1.5}
{"kind": "arithmetic", "operator": "/", "left": V, "right": V}
{"kind": "call", "function": "round", "arguments": [V, {"kind": "number", "value": 0}]}
{"kind": "members", "aggregate": "count", "where": P, "of": null}
```

`AT` is `"view"`, a wave number, `{"var": "a"}`, `"first"` or `"last"`. A constraint term is `"view"`, a wave number or `{"var": "a"}`. Key order is as written above. Derived concept definitions have their own documents (§5.3).

---

## 3. Compilation to DuckDB

### 3.1 Grounding (domain, `language/domain/grounding.py`)

`ground(predicate, view_wave) -> Predicate | bool` replaces each quantifier with the Or (Exists) or And (Every) of its body over the assignments, substituting each `WaveVar` with a `FixedWave` and resolving `ViewWave` in constraints. It folds constants: an empty Exists is `False`, an empty Every is `True`; `False` drops out of an Or and makes an And `False`, and dually. A rule whose ground form is a constant compiles to "everyone in the population" or "nobody". Ground predicates contain no quantifiers and no `WaveVar`; they may contain `ObservedWave` readings and `Compare`.

`readings(predicate, view_wave) -> frozenset[tuple[str, int]]` returns the readings of the ground rule; an `ObservedWave` reading contributes all four waves of its concept. Grounding is exact: `evaluate(ground(p, w), w, v) == evaluate(p, w, v)` for every input, which the evaluator tests check property-style over the fixture predicates.

### 3.2 SQL (`persistence/duckdb/rules/matching.py`, `persistence/duckdb/expressions.py`)

- The selection is today's: one CTE per `(concept, wave)` reading with `pid, reason, state, value`, joined to the view-wave population, `WHERE (condition) IS TRUE`.
- An `ObservedWave` reading adds one CTE over its four per-wave CTEs: `CASE WHEN r1.reason IS NULL THEN r1.… WHEN r2.reason IS NULL THEN r2.… … ELSE r1.… END` (FIRST; LAST reverses the order and falls back to wave 4). The domain declares this in the plan; the adapter only writes it.
- `Compare` compiles values to SQL: a reading is `leaf.value` or `leaf.state`, both `NULL` when missing; `a / b` is `CASE WHEN b = 0 THEN NULL ELSE a / b END`; `round(x, n)` is DuckDB's `round`. The comparison is then `(l) op (r)`, whose `NULL` is UNKNOWN.
- The condition and value SQL moves to `persistence/duckdb/expressions.py` so that derived concepts (§5.5) reuse it.
- `explain(predicate, view_wave, plans) -> str` returns the same statement with parameters written as SQL literals (strings quoted with `''` escaping), for display only; it is never executed.
- **Timeouts.** `matching_people` takes `timeout: float`; the adapter runs the query on a cursor and calls `cursor.interrupt()` from a `threading.Timer` (measured to stop a query within the timer's delay), then raises `RuleTimeout`. The rule check uses 5 s; cohort resolution and page scope use 30 s.

### 3.3 Measurements

Run read-only on `data/derived/nids.duckdb` through the real compiler, with quantifiers expanded by hand the way `ground` will (scripts under `/tmp`, not committed). Population: 31,141 people in wave 1, 52,764 in wave 4. Medians of 5 warm runs, while the machine had a load average of 12–19 on 14 cores, so treat them as upper estimates.

| rule | readings | ground conditions | view wave 1 | view wave 4 |
|---|---|---|---|---|
| one condition, `marital_status = married` | 1 | 1 | 21–30 ms | 15–17 ms |
| `exists waves a < b`: married, then divorced or separated | 4 | 12 | 70–117 ms | 104–110 ms |
| `every wave`: employed | 4 | 4 | 73–99 ms | 96 ms |
| `exists waves a -> b`: unemployed twice | 4 | 6 | 82–103 ms | 93–106 ms |
| employment changed between adjacent waves (per-state form) | 4 | 24 | 110–113 ms | 125–133 ms |
| `exists waves a, b`, 6 conditions over 4 concepts | 16 | 96 | 256–260 ms (762 in a load spike) | 359–367 ms (1,069 in a load spike) |
| `exists waves a < b < c`, 33 conditions per assignment | 8 | 132 | 295–325 ms | 492–511 ms |
| automatic concept (`adult.a_marstt`) in every wave | 4 | 4 | 30–36 ms | 35–45 ms |

Cost grows by about 15–25 ms per distinct reading, and with the number of conditions once there are more than about 100. The caps (32 readings, 256 conditions) bound the worst case at an estimated 1–1.5 s.

**Materialised long table.** Building one in a TEMP table (allowed on the read-only connection) for 5 concepts × 4 waves × all 56,375 people took 976 ms; `exists a < b` then ran in 56 ms (self-join) or 154 ms (pivot and expansion). It would pay off only after many rules over the same few concepts, it can't cover 3,000+ automatic concepts, it needs invalidation when user concepts change, and cursors don't share a connection's TEMP tables. **Decision: no long table in phase 5.** The facade LRU (per predicate and concept revision) and the cohort LRU already make repeat evaluations free. Revisit if the live check's p95 exceeds 1 s on rules users actually save; the place to add it is behind `PeopleMatcher`, with no contract change.

**Derived concepts** cost about one reading each: household income per resident 29–38 ms per wave, the dependency ratio through a resident-member aggregate 47–58 ms per wave (7,296 households in wave 1, 11,895 in wave 4).

### 3.4 Caches

- `RulesFacade` keys its LRU by `(predicate, view_wave, concepts.revision())`. `ConceptLookup` gains `revision() -> int`.
- `CohortsFacade` keys resolved members by `(cohort_id, version, concepts revision)` (the condition ADR 0009 anticipated). `PredicateRules` gains `revision() -> int`, implemented by `RulesFacade` from its concept lookup.

---

## 4. Rule semantics: use cases (`rules`)

```python
class RulesFacade:
    # unchanged: parse_filters, format_filters, to_document, from_document, validate, evaluate, matching_people
    def parse_rule(self, text: str) -> ParsedRule: ...  # RuleSyntaxError
    def format_readable(self, predicate: Predicate) -> str: ...
    def check(
        self, text: str, view_wave: int, *, count: bool, sql: bool, within: frozenset[int] | None
    ) -> RuleCheck: ...  # never raises for user mistakes
    def revision(self) -> int: ...


@dataclass(frozen=True)
class Diagnostic:
    message: str
    concept: str | None
    span: Span | None  # code points


@dataclass(frozen=True)
class RuleCheck:
    predicate: Predicate | None  # None when there are errors
    filters: tuple[str, ...] | None  # compact texts, one per top-level conjunct
    readable: str | None
    errors: tuple[Diagnostic, ...]
    warnings: tuple[Diagnostic, ...]
    count: int | None  # matching ∩ within, when count and no errors
    population: int | None  # people with a record in the wave (∩ within)
    sql: str | None
    elapsed_ms: int | None
```

- `check` parses, validates (`language.check` with terms from concepts), grounds and counts with a 5 s timeout. A timeout becomes the error "counting stopped after 5 s; simplify the rule or save it as a cohort", with `count: None`; the canonical texts and SQL are still returned.
- `matching_people` grounds before calling the port; validation errors still raise `ValueError` (phase 4 contract), and a timeout raises `RuleTimeout`.
- `PeopleMatcher` becomes `matching_people(predicate: Predicate | bool | None, view_wave, plans, timeout) -> tuple[int, ...]` plus `explain(predicate, view_wave, plans) -> str`. Plans are keyed by `(concept, wave)` as today.

---

## 5. Derived concepts

### 5.1 Definition language

A definition text is one of:

| form | example | result |
|---|---|---|
| formula (a value) | `household_income / household_residents` | number or money |
| aggregate formula (household) | `(count(members where age < 15) + count(members where age >= 65)) / count(members where age in 15..<65)` | number |
| flag (a predicate) | `age in 13..19 and employment_status = employed` | category, states `yes` and `no` |
| recode | `recode highest_education:` then lines `primary "Primary or less" = {…}`, …, `drop {…}` | category with the group keys as states |
| bins | `bins age:` then lines `child "Under 15" = ..<15`, `working_age "15 to 64" = 15..<65`, `older "65 and over" = 65..` | category with the bin keys as states |

- Readings in formulas and flags default to the wave being read (`ViewWave`); fixed waves (`@1`) and `@first`/`@last` are allowed, wave variables are not. Flags may contain quantifiers.
- **Members** are the people with a `person_wave` row in the wave whose `hhid` is the household and `is_resident` is true. Inside `members where …` and `members, …`, readings are the member's person concepts at the same wave; no quantifiers or wave references there.
- A label is optional; without one the state's label is its key.

### 5.2 Inference

`language/domain/inference.py`: `infer(definition, terms) -> Inferred(kind, unit, entity, states, waves)` or issues.

- **Kind and unit of a formula:**

  | expression | kind | unit |
  |---|---|---|
  | number literal | number | none |
  | reading | the concept's (number or money; a category is an error) | the concept's |
  | `a + b`, `a - b`, `min`, `max` | money if either side is money | sides must share a unit unless one is a literal: "household_income (per month) and household_residents (residents) have different units" |
  | `a * b` | the other side's if one side is a literal; else number | `ua × ub` |
  | `a / b` | `a`'s if `b` is a literal; number if units are equal; else `a`'s kind | none if equal; else `ua / ub` |
  | `abs`, `round` | the operand's | the operand's |
  | `count(members …)` | number | `people` |
  | `sum`, `mean`, `min`, `max` of members | the operand's | the operand's |

  The inferred unit is shown in the form and the user may replace it (stored as an override). This is a computed suggestion, not a substitute for missing data.
- **Entity:** person if any reading outside a members aggregate is a person concept; otherwise household. A household reading in a person concept is read for the person's household in that wave, as rules do.
- **Waves:** the waves in which every view-wave reading's concept is bound (fixed and observed readings don't restrict); for recode and bins, the input's waves; for aggregates, the member concepts' waves. Other waves are `not_collected`.
- **Recode:** the input must be a category; every input state must be in exactly one group or in `drop` (the error lists the unassigned states); 1–24 groups with unique keys. **Bins:** the input must be a number or money; bins ascend and don't overlap; gaps are allowed; 1–24 bins.
- References between derived concepts are allowed, without cycles and at most 4 deep.

### 5.3 Missing values

| situation | reason |
|---|---|
| an input reading is missing | that input's reason (the first missing operand, left to right) |
| division by zero | `out_of_range` |
| a recode input state listed in `drop` | `unmapped` |
| a bins input outside every bin | `out_of_range` |
| a flag whose predicate is UNKNOWN | `incomplete` (new) |
| any member's input to an aggregate is missing, or `count … where` is UNKNOWN for any member, or `mean`/`min`/`max` over no members | `incomplete` |

`MissingReason.INCOMPLETE = 'incomplete'` is added to the concepts vocabulary, so `x:missing(incomplete)` works in rules and the UI labels it "Incomplete inputs". Reasons are never invented for observed values: a flag that is TRUE or FALSE is observed.

### 5.4 Domain types and documents

```python
# language/domain/definitions.py
@dataclass(frozen=True)
class Formula:
    expression: Value


@dataclass(frozen=True)
class Flag:
    predicate: Predicate


@dataclass(frozen=True)
class Group:
    key: str
    label: str | None
    states: tuple[str, ...]


@dataclass(frozen=True)
class Recode:
    concept: str
    groups: tuple[Group, ...]
    drop: tuple[str, ...]


@dataclass(frozen=True)
class Bin:
    key: str
    label: str | None
    minimum: float | None
    maximum: float | None
    upper_inclusive: bool


@dataclass(frozen=True)
class Bins:
    concept: str
    bins: tuple[Bin, ...]


type Definition = Formula | Flag | Recode | Bins
```

```json
{"kind": "formula", "expression": V}
{"kind": "flag", "predicate": P}
{"kind": "recode", "concept": "highest_education",
 "groups": [{"key": "primary", "label": "Primary or less", "states": ["no_schooling", "grade_1"]}], "drop": ["other"]}
{"kind": "bins", "concept": "age",
 "bins": [{"key": "child", "label": "Under 15", "minimum": null, "maximum": 15, "upperInclusive": false}]}
```

`language` exposes `parse_definition(text) -> ParsedDefinition(definition, spans)`, `format_definition(definition) -> str` (readable; recode and bins one line per group or bin), `definition_to_document` and `definition_from_document`.

In `concepts`:

```python
class Provenance(StrEnum):  # + USER
    CURATED = 'curated'
    AUTOMATIC = 'automatic'
    USER = 'user'


@dataclass(frozen=True)
class Concept:  # + definition (KW_ONLY, default None); bindings are () when set
    ...
    definition: Definition | None = None


@dataclass(frozen=True)
class DerivedPlan:
    """Evaluate `definition` in the plan's wave over `inputs`, the plans of every (concept, wave) it reads; a flag's
    predicate is already ground for this wave. Missing values follow docs/design/phase5.md §5.3."""

    definition: Definition
    inputs: FrozenMap[tuple[str, int], ValuePlan]


@dataclass(frozen=True)
class ValuePlan:  # + derivation (KW_ONLY, default None)
    ...
    derivation: DerivedPlan | None = None

    @property
    def collected(self) -> bool:
        return bool(self.sources) or self.derivation is not None


@dataclass(frozen=True)
class ConceptValue:  # source becomes optional; group is 'derived' when it is None
    source: Source | None
```

Every `not plan.sources` check becomes `not plan.collected` (concepts `get_values`, domains `use_cases`, rules matching). Domain cards describe a derived concept's population as "people with usable values" instead of naming a source module.

### 5.5 Evaluation in DuckDB (`persistence/duckdb/concepts/derived.py`)

`relation(plan)` dispatches on `plan.derivation` and returns the same columns (`id, wave, value, state, missing_reason, source, record`, with `source` and `record` NULL):

- formula and flag: the input readings as CTEs (`relation` recursively), joined on the id; values and conditions through `persistence/duckdb/expressions.py`; the reason column is a `CASE` in the order of §5.3. A person concept reading a household input joins through `person_wave`.
- recode and bins: a `CASE` over the input's state or value.
- members: `person_wave` residents of the wave joined to each member reading, grouped by `hhid`, with `count(*) FILTER (…)` and the reason rules of §5.3 (as measured in §3.3).

The Python reference is `language.derive(definition, values, members) -> Value`; adapter tests compare SQL against it on known households and people.

**Decided after P5-5b (2026-11-14).** A derived category concept has states but no raw codes, so its sample position and domain card count readings by **state key** where a sourced category counts by raw code. P5-5b left `counts()` raising `NotImplementedError` for this case; P5-6 implements it before user flag, recode and bins concepts become creatable: `GroupCounts` gains `states` (state key to count), which a derived category fills and leaves `values` empty, and the card's bars and shown value are state labels. Open: DuckDB `round(x, n)` and the evaluator's `round_half_away` differ on exact ties of binary doubles (household 106715: 288.27 against 288.28). One must be made to match the other before `round` appears in rule comparisons; until then the adapter test allows 0.01.

### 5.6 User concepts: store and facade

```sql
CREATE TABLE IF NOT EXISTS user_concept (
    key        TEXT PRIMARY KEY,               -- 'my.<name>'
    title      TEXT NOT NULL,
    unit       TEXT,                           -- override; NULL means the inferred unit
    note       TEXT NOT NULL DEFAULT '',
    definition TEXT NOT NULL,                  -- definition document (§5.4)
    created    TEXT NOT NULL,
    updated    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_concept_revision (revision INTEGER NOT NULL);  -- one row, bumped on every write
```

The adapter (`persistence/sqlite/user_concepts.py`, `SqliteUserConceptStore`) creates the tables if absent, as `views` does; the cohort schema's `user_version` is untouched.

```python
# concepts/application/ports.py
class UserConceptStore(Protocol):
    def all(self) -> tuple[StoredConcept, ...]: ...          # key order
    def get(self, key: str) -> StoredConcept | None: ...
    def add(self, concept: NewConcept) -> StoredConcept: ...  # ConceptConflict on a taken key
    def replace(self, key: str, concept: NewConcept) -> StoredConcept | None: ...
    def remove(self, key: str) -> bool: ...
    def revision(self) -> int: ...

StoredConcept(key, title, unit: str | None, note, definition: str, created, updated)
NewConcept(key, title, unit: str | None, note, definition: str)
```

`ConceptsFacade` additions:

```python
def revision(self) -> int
def check_definition(self, text: str, key: str | None = None) -> DefinitionCheck
    # DefinitionCheck(definition | None, readable | None, errors, warnings, kind, unit, entity, waves, states)
def user_concepts(self) -> tuple[UserConceptSummary, ...]   # status ok | invalid, issues; never raises for one row
def create_concept(self, key, title, definition_text, unit, note) -> Concept       # InvalidConceptRequest, ConceptConflict
def update_concept(self, key, *, title=None, definition_text=None, unit=None, note=None) -> Concept
def delete_concept(self, key) -> None                        # ConceptInUse(dependents) when other user concepts read it
```

- **Resolution order** in `get_concept`: curated, then user (`my.` keys), then automatic.
- **Keys:** `my.` + `[a-z][a-z0-9_]*`, at most 48 characters; immutable (renaming would break every rule naming it; create a new concept instead). Title 1–80 characters, definition at most 4,000.
- **Invalid user concepts.** A stored definition that no longer checks (an input deleted or changed kind) makes the concept `invalid`: listing and detail show the issues; `plan` raises `ConceptInvalid`, which rule validation reports as an error on the rule ("my.x is invalid: …"), so cohorts using it become `invalid` through ADR 0009's path.
- **Deletion** is refused while another user concept reads the concept. Cohorts that name it become invalid and show the fix panel (ADR 0009); the delete confirmation in the UI says so.
- **Edits are live.** Changing a definition changes every dynamic cohort that uses it, at the next request (the revision is in the cache keys). Concepts have no versions in phase 5.
- **Curated derived concepts** live in `concepts.toml` with `definition = "…"` and no bindings, and must state `kind` and `entity`, which the startup validator checks against inference. P5-5a seeds two: `income_per_capita` (household, money, `household_income / household_residents`) and `dependency_ratio` (household, number, the aggregate formula in §5.1).
- User concepts are mutable, so they are not in the versioned `/metadata` catalogue; concept search and detail serve them, with `Cache-Control: no-store`.

---

## 6. The raw SQL escape hatch: rejected

Measured on the app's connection (`duckdb.connect(path, read_only=True)`, DuckDB 2.0.0): `read_csv` and `glob` read arbitrary files, `COPY (…) TO '<file>'` writes them, `INSTALL httpfs` downloads an extension, `CREATE TEMP TABLE` and `SET threads` succeed. Only writes to the database file and `ATTACH` fail. With `enable_external_access = false` and `lock_configuration = true` every file and network path fails and configuration is frozen, but DuckDB refuses a second in-process connection to the same file with a different configuration, so the setting would apply to the whole app and to every test that opens the file.

A locked-down escape hatch is technically possible (that configuration, `memory_limit`, one statement checked by DuckDB's parser to be a `SELECT`, a `pid` column, a timeout through `interrupt`). It is rejected because:

- it bypasses three-valued logic and missing reasons (ADR 0004), and concept harmonisation (ADR 0001), the two guarantees every other selection has;
- a cohort stored as SQL can't be shown as chips or readable text, compared, or validated when concepts change; it fails at evaluation time;
- a local HTTP endpoint that executes SQL is an attack surface for any web page that can reach `localhost` (cross-site requests, DNS rebinding), and its safety would rest on DuckDB configuration staying locked across upgrades;
- what it would add is mostly covered: every numeric column is already an automatic concept, derived concepts cover arithmetic and household aggregates, phase 6 adds relational functions, and "Show SQL" (§8) gives a runnable statement to paste into the DuckDB CLI on the file.

Recorded as a finding, not done here: hardening the app's connections with `enable_external_access = false` is cheap defence in depth, but it changes how tests and scripts open the file.

---

## 7. Module ownership

| Module | Owns after phase 5 | Change |
|---|---|---|
| **`language`** (new) | The syntax tree (predicates, wave references, values, definitions); the rule parser and both formatters; the `f=` condition atom; JSON documents; grounding; static checks against `ConceptTerms`; kind, unit and wave inference for definitions; the reference evaluator (`evaluate`, `derive`) | Created in P5-0 from `rules/domain/{predicates,syntax,documents}.py`; P5-3 moves `validation.py` and `evaluation.py` in. Pure: imports only the standard library. Its facade (`LanguageFacade.from_ports()`, no ports) satisfies the module rule; callers use root exports |
| `rules` | Selecting people for a predicate (`matching_people`, `check`, `explain`), validation against concepts, caches | Re-exports the node types it already exports, so existing import sites don't change |
| `concepts` | Curated, automatic and now derived and user concepts; value plans including derivations | Gains `UserConceptStore`, `DerivedPlan`, the `incomplete` reason, CRUD and `check_definition` |
| `cohorts` | Unchanged; dynamic cohorts store any predicate document, including temporal ones | Cache key gains the concept revision |
| `distributions`, `trajectories`, `domains` | Unchanged contracts; derived concepts flow through `plan`/`relation` | `collected` instead of `sources`; cards handle `source is None` |

**Why a new module.** Derived concepts embed predicates (flags, `count … where`) and values, so `concepts` needs the tree, the parser, inference and the evaluator. `rules` already imports `concepts` (its ports name `Concept` and `ValuePlan`), so `concepts` importing `rules` would be a cycle. A pure `language` module that both import removes it, and gives phase 6's relational nodes one home. Import contracts: `language` imports nothing outside the standard library; `rules` and `concepts` domain layers may import the `language` root (the "domain imports only the standard library and itself" contract for `rules` gains that exception).

---

## 8. API

Conventions as phase 4: JSON bodies, `Cache-Control: no-store`, snake_case fields, the error envelope with `code`, `message` and optional `issues`. `Diagnostic` in JSON is `{"message": str, "concept": str|null, "start": int|null, "end": int|null}` (code points). Phase 4's `Issue` JSON gains the optional `start`/`end` (null outside the editor).

New routes go in `explorer/api/rules.py` and `explorer/api/concepts.py`. The three concept routes in `app.py` (`/concepts/<key>/coverage`, `/concepts/search`, `/concepts/<key>`) move into `api/concepts.py` unchanged.

### 8.1 `POST /rules/check`

```json
{"text": "exists waves a < b: marital_status@a in {married, living_with_partner} and marital_status@b = divorced_separated",
 "wave": 1, "cohort": null, "count": true, "sql": false}
```

```json
{"ok": true,
 "filters": ["exists waves a<b:marital_status:married,living_with_partner@a;marital_status:divorced_separated@b"],
 "readable": "exists waves a < b:\n  marital_status@a in {married, living_with_partner} and marital_status@b = divorced_separated",
 "errors": [], "warnings": [],
 "count": 308, "population": 31141, "sql": null, "elapsed_ms": 87}
```

```json
{"ok": false, "filters": null, "readable": null,
 "errors": [{"message": "no concept is called 'mariatl_status'", "concept": "mariatl_status", "start": 20, "end": 34}],
 "warnings": [], "count": null, "population": null, "sql": null, "elapsed_ms": null}
```

- `text` ≤ 4,000 characters; `wave` 1–4 (defaults to the cohort's wave when `cohort` is set); `count` defaults to true, `sql` to false.
- `population` is the people with a record in `wave`, within the cohort when one is given; `count` is the matching people within it.
- Always 200 for anything about the rule, including syntax errors and timeouts. 400 `invalid_request` only for a malformed body; 404/409 for the cohort scope (phase 4 handlers).

### 8.2 Concepts

| Method and path | Body | Answer |
|---|---|---|
| `POST /concepts/check` | `{"definition": str, "key": str\|null}` | `{"ok", "errors", "warnings", "readable", "kind", "unit", "entity", "waves": [int], "states": [{"key","label"}]\|null}` |
| `GET /concepts?provenance=user` | — | `{"concepts": [{"key","title","kind","unit","entity","waves","status","issues","updated"}]}` |
| `POST /concepts` | `{"key", "title", "definition", "unit": str\|null, "note": str}` | 201 concept detail. 400 with `issues`; 409 `key_taken` |
| `PATCH /concepts/<key>` | any of `title`, `definition`, `unit`, `note` | concept detail. 400; 404; 400 for a curated or automatic key ("only your own concepts can be changed") |
| `DELETE /concepts/<key>` | — | 204. 404; 409 `concept_in_use` with `"dependents": ["my.y"]` |

Concept detail (`GET /concepts/<key>`) gains `"provenance": "curated"|"automatic"|"user"`, `"definition": str|null` (readable canonical text), `"status": "ok"|"invalid"` and `"issues": [Diagnostic]`. `/concepts/search` includes user concepts after curated ones.

```json
POST /concepts
{"key": "my.income_per_capita", "title": "Income per resident",
 "definition": "household_income / household_residents", "unit": "per month per resident", "note": ""}
```

### 8.3 Saving a rule as a cohort

The editor posts phase 4's `POST /cohorts` with `filters` from the check response. Because `filters` are parsed by the rule parser, temporal rules need no new cohort endpoint, and `CohortDetail.filters` returns compact texts that the editor formats as readable text.

---

## 9. Frontend

### 9.1 `features/language` (TypeScript codec)

P5-2 moves `features/filters/syntax.ts` here and adds the parser. Exports:

```ts
export type Predicate = And | Or | Not | Condition | Exists | Every;    // the JSON document shapes of §2.5
export type Value = Reading | NumberValue | Arithmetic | Call | Members;
export type Definition = Formula | Flag | Recode | Bins;
export function parseRule(text: string): { predicate: Predicate; spans: Map<string, Span> };  // RuleSyntaxError
export function parseDefinition(text: string): { definition: Definition; spans: Map<string, Span> };
export function formatCompact(p: Predicate): string;
export function formatReadable(p: Predicate): string;
export function formatDefinition(d: Definition): string;
export function parseExpression(text: string): Predicate;   // = parseRule(text).predicate (phase 4 name kept)
export function parseFilters(texts: readonly string[]): And | null;
export function formatExpression(p: Predicate): string;      // = formatCompact
export function formatFilters(p: And): string[];
export function expectedAt(text: string, cursor: number): Expectation;  // autocomplete context
export function codePointOffset(text: string, utf16: number): number;
export function utf16Offset(text: string, codePoint: number): number;
```

`Expectation = {replace: Span, options: Array<{kind: "concept"} | {kind: "state", concept: string} | {kind: "reason"} | {kind: "wave"} | {kind: "variable", names: string[]} | {kind: "keyword", words: string[]} | {kind: "function", names: string[]}>}`. Span map keys are paths joined with `.` (`""` for the root).

### 9.2 `features/rules` (editor)

- `RuleEditor` (client leaf, CodeMirror 6): props `{value, mode: "rule" | "definition", wave, cohort, onChange(text), onCheck(result)}`. It highlights from the TS tokenizer, shows TS syntax errors immediately as lint diagnostics, and calls `POST /rules/check` (or `/concepts/check` in definition mode) 300 ms after the last keystroke that parses, aborting the previous request.
- **Autocomplete** from `expectedAt`: concepts through `GET /concepts/search?q=`, states and reasons from `GET /concepts/<key>` (cached per key for the page), keywords, variables and functions from the codec.
- `RuleCheckPanel`: count of population ("308 of 31,141 people in wave 1"), elapsed time, warnings, errors with "line:column", and a "SQL" disclosure that re-checks with `sql: true` and offers "Copy".
- **Save:** "Save as cohort" (name, dynamic or snapshot; a Server Action posting `POST /cohorts` with `filters`, then redirecting to `/cohorts/<id>`); "Save as concept" (key after `my.`, title, unit prefilled from the check, note; posts `POST /concepts` with the readable text as `definition`, where a predicate becomes a flag).
- **Routes:** `app/rules/page.tsx` (URL state `wave`, `cohort`, `f`: once the text checks, the page replaces `f` with the compact texts, so the URL is the rule and "Open in overview" carries it). The filters' "Edit as text" field becomes `RuleEditor`. The shell navigation gets "Rules".
- Dependency: `@codemirror/state`, `@codemirror/view`, `@codemirror/autocomplete`, `@codemirror/lint`, `@codemirror/commands`. Reason: range diagnostics, an accessible completion popup and keyboard handling are expensive to get right on a `textarea`; CodeMirror 6 is modular and runs only in this client leaf.

### 9.3 `features/concepts` (derived concepts)

- `app/concepts/new/page.tsx` and `app/concepts/[key]/edit/page.tsx`: `ConceptForm` (key, title, unit, note, and `RuleEditor` in definition mode, showing inferred kind, unit, entity and waves).
- The concept detail page shows a derived concept's definition and, for user concepts, Edit and Delete (a 409 `concept_in_use` lists the dependents; the confirmation warns that cohorts using it become invalid).
- `/concepts` lists "Your concepts" with status and issues.

---

## 10. PR split

All PRs stay at or under 20 production files (tests and fixtures excluded). "Contract" names the sections each builds against; they are frozen for the phase. At most two agents run tests at the same time (user rule), so wave 1's eight jobs share two test slots.

| PR | Scope | Prod files (≈) | Depends on | Runs | Model | Contract |
|---|---|---|---|---|---|---|
| **P5-0** contracts | Create `language` (`__init__`, `facade`, `domain/tree.py` with every node of §2.1, `compact.py` = the moved `syntax.py`, `documents.py` with the new kinds, `definitions.py` with types and documents); rules re-exports and import updates; `MissingReason.INCOMPLETE`, `Provenance.USER`, `Concept.definition`, `DerivedPlan`, `ValuePlan.derivation` and `collected`; `match` statements over predicates get explicit `NotImplementedError` cases for the new nodes; import-linter contracts; `ARCHITECTURE.md` (modules table, ADR index); `tests/fixtures/rule_language_cases.json` written from this document | 18 | — | Wave 0, alone | Opus (the seam everything builds on) | §1, §2.1, §2.5, §5.4 |
| **P5-1** Python parser and formatters | `language/domain/parser.py`, `formatting.py`, `spans.py`, compact atom extensions (`@var`, `@first`, `@last`), `RuleSyntaxError`; `parse_filters` routed through the rule parser; the two fixture rows of §1.1 | 6 | P5-0 | Wave 1 | Opus | §1 |
| **P5-2** TypeScript codec | `features/language/*` (moved `syntax.ts`, parser, formatters, `expectedAt`, offsets, types), filters imports | 14 | P5-0 fixture | Wave 1 | Opus | §1, §9.1 |
| **P5-3** language semantics and rules use cases | Move `validation.py`/`evaluation.py` into `language` and extend (§2.3, §2.4); `grounding.py`; `inference.py` and `derive` (§5.2, §5.3); `rules` `check`, `parse_rule`, `format_readable`, `revision`, timeout and grounding in `matching_people`, LRU key; `PeopleMatcher` port change; cohorts cache key | 12 | P5-0 | Wave 1 (builds trees by hand; no parser needed) | Opus | §2, §3.1, §3.4, §4, §5.2–5.3 |
| **P5-4** DuckDB compiler | `persistence/duckdb/expressions.py`, `rules/matching.py` (ground input, constants, observed readings, `Compare`, `explain`, interrupt timeout) | 3 | P5-0; P5-3 for the final integration commit | Wave 1 | Sonnet (closely specified; contract tests against the evaluator) | §3.2 |
| **P5-5a** derived concepts in `concepts` | Domain (keys, resolution, waves, cycles), `UserConceptStore` port, DTOs, errors, use cases, facade, TOML `definition` support and validator check, two seed concepts | 11 | P5-0; P5-3 for inference and checks (fakes until it merges) | Wave 1 | Opus (new structure) | §5 |
| **P5-5b** derived concept adapters | `persistence/sqlite/user_concepts.py`, `persistence/duckdb/concepts/derived.py`, `values.py` dispatch, `ConceptValue.source` optional and its consumers (domains cards and use cases, distributions, concepts use cases), composition | 10 | P5-0; P5-4's `expressions.py` and P5-3's `derive` for the final commit | Wave 1 | Sonnet, with an Opus review (touches four modules' consumers) | §5.4–5.6 |
| **P5-7** rule editor frontend | `features/rules/*`, `app/rules/page.tsx`, "Edit as text" → `RuleEditor`, shell nav entry, `package.json` | 14 | P5-2 (types from §9.1 until it merges); API payloads §8 | Wave 1 (Zod tests on §8 examples) | Opus (new feature and dependency) | §8, §9.2 |
| **P5-8** derived concept frontend | `features/concepts` api/actions/components, `/concepts/new`, `/concepts/[key]/edit`, detail and list changes | 9 | P5-7's `RuleEditor` (props fixed in §9.2; a local stub with those props until it merges) | Wave 1 | Sonnet | §8.2, §9.3 |
| **P5-6** API | `api/rules.py`, `api/concepts.py` (moved routes plus §8.2), route removal in `app.py`, error codes, composition, protocol contract check entries | 6 | P5-1, P5-3, P5-4, P5-5a, P5-5b | Wave 2 | Sonnet | §8 |

- **Parallelism.** Wave 1 runs eight jobs. Backend jobs touch disjoint files except `composition.py` and `pyproject.toml` (trivial conflicts; land P5-1 and P5-3 first). Frontend jobs share only `features/filters` (P5-2 changes imports, P5-7 the edit field: land P5-2 first).
- **Integration.** After wave 2, the frontend PRs swap their payload fixtures and the `RuleEditor` stub for the real things, and run the shared fixture in both languages plus the API tests.
- **Phase 4 dependency.** P5-7 doesn't need P4-7 (it posts `POST /cohorts` itself) but links to `/cohorts/<id>`, which P4-7 builds.

### 10.1 Shared fixture (`tests/fixtures/rule_language_cases.json`)

Sections, all run by Python (`tests/test_language_syntax_shared.py`) and TypeScript (`features/language/syntax.test.ts`) except where marked:

- `expressions`: `{text, predicate (document), compact: [f= texts], readable}`. At least every row of §1.8, every sugar form, every node kind, every wave reference, each line-breaking rule, and mixed styles.
- `definitions`: `{text, definition (document), readable}`: a formula, an aggregate formula, a flag with a quantifier, a recode with labels and `drop`, bins with a gap.
- `invalid`: `{text, start, end, message}`: every row of §1.6 that the parser raises, plus empty text, unclosed set, `->` between fixed waves written in a binder, `round` without digits, unknown function, a reserved word as a variable, a string with a newline.
- `checks` (Python and TS read the expected messages; only Python runs them): `{text, terms, errors: [{message, path}], warnings: [...]}` over a small fixed concept vocabulary in the fixture.
- `evaluation` (Python only): `{text, view_wave, values, truth}` including the §2.2 gap table and De Morgan pairs.
- `completions` (TypeScript only): `{text, cursor, expect}`.

The old `filter_syntax_cases.json` stays and both parsers keep passing it (with the two rows of §1.1 changed).

---

## 11. Tests per layer

Run only the focused tests for touched files (user rule). Each PR lists its own.

| Layer | Tests |
|---|---|
| language syntax | Both fixtures, both languages; round trips `parse → format → parse` in both styles over every fixture tree; sugar desugaring and fresh names; spans for every node path; nesting and size limits |
| language checks | The `checks` section; each new error and warning of §2.3; issues inside quantifier bodies carry paths |
| language evaluation and grounding | Kleene tables for Exists and Every over TRUE, FALSE and UNKNOWN bodies, empty domains, De Morgan; observed waves (all missing, first wave missing, last observed); Compare with missing sides and division by zero; `round` half away from zero; `evaluate(ground(p, w), w, v) == evaluate(p, w, v)` for every fixture predicate, view wave and generated value sets |
| language inference | Each row of §5.2's table; recode coverage errors; overlapping bins; cycles and depth through a fake terms map |
| rules application | `check` with fake ports: syntax error, validation error, timeout, count within a cohort, SQL flag; LRU invalidated by a revision change |
| rules adapter (`test_rules_matching.py`) | For temporal and Compare fixture rules over known people in the real file, SQL selection equals the reference evaluator; observed readings; constant ground rules; `explain` output parses as SQL in DuckDB (`EXPLAIN` it); timeout interrupts |
| concepts application (fake store) | create, update, delete (refused with dependents), invalid status after an input disappears, resolution order, keys and titles |
| concepts adapters | sqlite store CRUD, key conflict, revision bumps, tables created on an existing cohort store; derived SQL equals `derive` on known households (income per capita, dependency ratio including zero working-age members) and people (a flag, a recode, bins); `incomplete` from a member with missing age |
| consumers | distributions, trajectories, a domain card and the person timeline each work with a derived concept (one test each) |
| API (`tests/test_rules_routes.py`, `tests/test_concepts_routes.py`) | `/rules/check` shapes for ok, syntax error, validation error, timeout (monkeypatched timeout), cohort scope 404/409; concept CRUD and check, `key_taken`, `concept_in_use`, curated key refused; moved routes unchanged |
| frontend (vitest) | `syntax.test.ts` over both fixtures plus `completions`; offset conversion; Zod schemas parse the §8 examples; `RuleEditor` debounce and abort (fake timers, mocked fetch) |
| contract | `scripts/verify_protocol_cache.js` fetches `/rules/check` and `GET /concepts?provenance=user` and validates them |

No end-to-end suite is added.

## 12. Required doc updates during implementation

- `docs/ARCHITECTURE.md` (P5-0): a `language` row in the modules table; `rules` reworded to "selecting people for a predicate; validation against concepts"; `concepts` to include derived and user concepts; the import-contract exception for `language`; ADRs 0012–0015 in the index.
- `docs/EXPLORER.md`, if it documents filters: the rule language and the editor (P5-7).
- `docs/EXPLORER_PLAN.md`: done in this design PR.

## 13. Risks

- **Two parsers drift.** Mitigated by one fixture that pins trees, both canonical texts, error messages and spans. A message change is a fixture change, reviewed once.
- **The `f=` parser swap** touches every URL. The old fixture runs unchanged except two rows; URLs written by the app are canonical and unaffected.
- **Kleene surprises in temporal rules.** `every wave` excludes late joiners; `->` treats gaps as unknown. The validator warns, the editor shows warnings beside the count, and §2.2's table goes into the editor's help.
- **Heavy rules.** Up to ~1–1.5 s at the caps under load, longer on a busy machine. The 5 s budget, the caps, debouncing and the LRU bound it; the long table remains the fallback plan behind the same port.
- **Live user concepts.** Editing a definition silently changes dynamic cohorts that use it, and past cohort versions can't be reproduced. Accepted for phase 5; concept versions can be added later because cohorts store keys, not values.
- **The `language` move** churns imports. Mitigated by `rules` re-exporting the existing node types and by P5-0 landing alone.
- **Reserved words** may collide with future curated keys; the concepts validator rejects them at startup.
- **CodeMirror** is a new dependency confined to two client leaves.
- **Phase 4 frontend (P4-7 to P4-9) is not merged yet.** P5-7 posts cohorts itself; its link to `/cohorts/<id>` works once P4-7 lands.

## Findings (not done here)

- Harden the app's DuckDB connections with `enable_external_access = false` and `lock_configuration = true` (§6); tests and scripts that open the file in the same process must use the same configuration.
- Sugar for "in every wave the person was interviewed" (`in every observed wave`), if users keep writing the gap pattern by hand.
- Coarse education groups as a curated recode (phase 1 deferred them), once someone decides the grouping.
