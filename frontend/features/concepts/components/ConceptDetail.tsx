import type { Binding, Concept } from "../api";
import { WAVES } from "../labels";
import styles from "./ConceptDetail.module.css";

function range({ minimum, maximum }: Binding): string {
  if (minimum !== null && maximum !== null) return `${minimum} to ${maximum}`;
  if (minimum !== null) return `at least ${minimum}`;
  if (maximum !== null) return `at most ${maximum}`;
  return "no limits";
}

function byCode(map: Record<string, string>): [string, string][] {
  return Object.entries(map).sort(([a], [b]) => Number(a) - Number(b));
}

// A concept's definition: its states and, per wave, the sources it reads in
// priority order with their code maps, missing and dropped codes and range.
// The page header (title, key, note) belongs to the route.
export function ConceptDetail({ concept }: { concept: Concept }) {
  const labels = new Map(
    concept.states.map((state) => [state.key, state.label]),
  );
  const uncollected = WAVES.filter((wave) => !concept.waves.includes(wave));
  return (
    <>
      {concept.states.length > 0 && (
        <section aria-labelledby="states" className={styles.section}>
          <h2 id="states">States</h2>
          <ul className={styles.states}>
            {concept.states.map((state) => (
              <li key={state.key}>
                {state.label} <code>{state.key}</code>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="sources" className={styles.section}>
        <h2 id="sources">Sources and code maps</h2>
        <p className={styles.hint}>
          Sources are listed in priority order: the first source holding a
          record for the {concept.entity} supplies the value. Values are
          compared only within the same comparison group.
          {uncollected.length > 0 &&
            ` Not collected in wave ${uncollected.join(", ")}.`}
        </p>
        <div className={styles.bindings}>
          {concept.bindings.map((binding) => (
            <article key={binding.waves.join()} className={styles.binding}>
              <h3>
                Wave{binding.waves.length > 1 && "s"} {binding.waves.join(", ")}
              </h3>
              {concept.kind !== "category" && (
                <p className={styles.small}>Valid range: {range(binding)}</p>
              )}
              <ol className={styles.sources}>
                {binding.sources.map((source) => (
                  <li key={`${source.module}.${source.column}`}>
                    <p className={styles.source}>
                      <code>
                        {source.module}.{source.column}
                      </code>
                      <span className={styles.group}>
                        Comparison group <code>{source.group}</code>
                      </span>
                    </p>
                    {Object.keys(source.codes).length > 0 && (
                      <table className={styles.codes}>
                        <caption className="sr-only">
                          Code map of {source.module}.{source.column}
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Code</th>
                            <th scope="col">State</th>
                          </tr>
                        </thead>
                        <tbody>
                          {byCode(source.codes).map(([code, state]) => (
                            <tr key={code}>
                              <td>{code}</td>
                              <td>{labels.get(state) ?? state}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                    <p className={styles.small}>
                      Missing codes:{" "}
                      {source.missing.length > 0
                        ? source.missing.join(", ")
                        : "none"}
                    </p>
                    {Object.keys(source.dropped).length > 0 && (
                      <dl className={styles.dropped}>
                        <dt>Dropped codes</dt>
                        {byCode(source.dropped).map(([code, reason]) => (
                          <dd key={code}>
                            <strong>{code}</strong>: {reason}
                          </dd>
                        ))}
                      </dl>
                    )}
                  </li>
                ))}
              </ol>
            </article>
          ))}
        </div>
      </section>
    </>
  );
}
