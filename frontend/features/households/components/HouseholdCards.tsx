import { ConceptCard } from "@/features/domains";
import { EmptyState, Tabs } from "@/ui";
import type { DomainChoice, HouseholdCards as Cards } from "../api";
import styles from "./HouseholdCards.module.css";

// The household's measures in one domain: a tab per domain that holds a
// household concept, then a ConceptCard per household concept, each placing
// the household among the cohort's households.
export function HouseholdCards({
  cards,
  domains,
  domainHref,
}: {
  cards: Cards;
  domains: DomainChoice[];
  domainHref: (domain: string) => string;
}) {
  return (
    <section className={styles.cards} aria-labelledby="household-cards-title">
      <h2 id="household-cards-title" className={styles.title}>
        Household measures
      </h2>
      {domains.length > 1 ? (
        <Tabs
          label="Domain"
          items={domains.map((domain) => ({
            label: domain.name,
            href: domainHref(domain.id),
            current: domain.id === cards.domain,
          }))}
        />
      ) : null}
      {cards.cards.length ? (
        <div className={styles.grid}>
          {cards.cards.map((card, i) => (
            <ConceptCard key={`${i}-${card.indicator.title}`} card={card} />
          ))}
        </div>
      ) : (
        <EmptyState
          title="This domain has no household measures"
          body="Its concepts describe people, not households. Choose another domain."
        />
      )}
    </section>
  );
}
