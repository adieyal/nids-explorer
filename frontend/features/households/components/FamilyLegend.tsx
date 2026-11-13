// What each kind of line in a family diagram means.
export function FamilyLegend() {
  return (
    <div className="family-legend">
      <span className="family-mother">Mother → child</span>
      <span className="family-father">Father → child</span>
      <span className="family-married">Married</span>
      <span className="family-cohabiting">Living together</span>
      <span className="family-partner">Partner · status not established</span>
      <span className="family-head">Reported relation to head</span>
    </div>
  );
}
