import type { Family } from "@/lib/api";

// The relationship readings behind a family diagram, and its notes.
export function FamilyEvidence({ family }: { family: Family }) {
  return (
    <>
      {family.notes.length > 0 && (
        <ul className="family-notes">
          {family.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      <details className="family-evidence">
        <summary>Relationship evidence and unlinked records</summary>
        <p>
          No couple is inferred from shared children. Conflicting parent IDs are
          retained separately. No relationship is carried in from another wave.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Person</th>
                <th>Field</th>
                <th>Raw code</th>
                <th>Recorded response</th>
              </tr>
            </thead>
            <tbody>
              {family.readings.map((reading, index) => (
                <tr key={`${reading.person}-${reading.field}-${index}`}>
                  <td>{reading.person}</td>
                  <td>
                    <code>{reading.field}</code>
                  </td>
                  <td>{reading.raw}</td>
                  <td>
                    {reading.relationship.label}
                    {reading.relationship.pid
                      ? ` · ${reading.relationship.pid}`
                      : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
