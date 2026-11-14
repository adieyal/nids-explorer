import type { z } from "zod";
import type { indicatorSchema } from "@/lib/api";
import { formatConceptNumber, formatMoney, number } from "@/ui/format";

// A number or money value as the whole explorer shows it: rand without cents,
// other numbers with at most one decimal. The indicator's measure says which.
function amount(card: ConceptCardData, value: number) {
  return card.indicator.measure === "money"
    ? formatMoney(value)
    : formatConceptNumber(value, card.indicator.unit);
}

export type ConceptCardData = z.infer<typeof indicatorSchema>;

// One concept's value with its position in the sample: the percentile card
// moved unchanged from the person page. Its classes are the global ones.
export function ConceptCard({ card }: { card: ConceptCardData }) {
  return (
    <article className="indicator-card">
      <header>
        <h3>{card.indicator.title}</h3>
        <p className="indicator-value">
          {typeof card.value === "number"
            ? amount(card, card.value)
            : card.value}
        </p>
        <p className="indicator-unit">{card.indicator.unit}</p>
      </header>
      {card.numeric?.percentile != null && (
        <>
          <div className="rank-heading">
            <span>Sample position</span>
            <strong>Percentile {card.numeric.percentile.toFixed(1)}</strong>
          </div>
          <div
            className="percentile-graphic"
            role="img"
            aria-label={`Percentile ${card.numeric.percentile.toFixed(1)} of ${number(card.numeric.count)} usable values. Midpoint rank for ties.`}
          >
            <div className="percentile-track">
              <i />
              <i />
              <i />
              <i />
              <span
                className="percentile-marker"
                style={{ left: `${card.numeric.percentile}%` }}
              />
            </div>
            <div className="percentile-axis">
              <span>0</span>
              <span>25</span>
              <span>50</span>
              <span>75</span>
              <span>100</span>
            </div>
          </div>
          <div className="rank-breakdown">
            <span>
              {((100 * card.numeric.below) / card.numeric.count).toFixed(1)}%
              below
            </span>
            <span>
              {((100 * card.numeric.equal) / card.numeric.count).toFixed(1)}%
              same
            </span>
            <span>
              {((100 * card.numeric.above) / card.numeric.count).toFixed(1)}%
              above
            </span>
          </div>
        </>
      )}
      {card.numeric && (
        <p>
          Sample median{" "}
          <strong>
            {card.numeric.median == null
              ? "Not recorded"
              : amount(card, card.numeric.median)}
          </strong>
        </p>
      )}
      {card.same_percent != null && (
        <p>
          <strong>{card.same_percent.toFixed(1)}%</strong> have the same
          recorded response
        </p>
      )}
      {card.categories.map((bar) => (
        <div
          className={`category-row ${bar.current ? "is-current" : ""}`}
          key={bar.label}
        >
          <div className="category-label">
            <span>
              {bar.label}
              {bar.current && <b className="you-tag">This person</b>}
            </span>
            <strong>{bar.percent.toFixed(1)}%</strong>
          </div>
          <div className="category-track">
            <i style={{ width: `${bar.percent}%` }} />
          </div>
        </div>
      ))}
      {card.explanation && <p>{card.explanation}</p>}
      <p className="comparison-population">
        {card.population}
        <br />
        {number(card.total - card.excluded)} usable · {number(card.excluded)}{" "}
        excluded of {number(card.total)}
      </p>
      {card.indicator.note && (
        <p className="indicator-note">{card.indicator.note}</p>
      )}
      {card.variable && (
        <details>
          <summary>Source and comparison details</summary>
          <p>
            <code>{card.variable.source_name}</code> · {card.variable.label}
          </p>
          <p>
            Raw current value: <code>{card.raw}</code>
          </p>
          <p className="path">{card.variable.source}</p>
          <p>
            Percentiles use midpoint ranks for ties. Missing and inapplicable
            values are excluded, never filled with zero.
          </p>
        </details>
      )}
    </article>
  );
}
