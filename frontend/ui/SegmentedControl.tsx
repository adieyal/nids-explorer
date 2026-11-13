"use client";
import Link from "next/link";
import { useRef, type KeyboardEvent } from "react";
import { formatNumber } from "./format";
import styles from "./SegmentedControl.module.css";

export type SegmentOption<V extends string | number> = {
  value: V;
  label: string;
  count?: number;
  // A link target for this option. A Server Component can't pass hrefFor (a
  // function) to this client component, so it computes the hrefs instead.
  href?: string;
};

type Props<V extends string | number> = {
  name: string;
  // Accessible name for the group, e.g. "Wave".
  label?: string;
  options: SegmentOption<V>[];
  value: V;
  onChange?: (value: V) => void;
  hrefFor?: (value: V) => string;
};

const NEXT: Record<string, number> = {
  ArrowRight: 1,
  ArrowDown: 1,
  ArrowLeft: -1,
  ArrowUp: -1,
};

// A filter within a view: a few mutually exclusive options in one row.
// With onChange it is a radio group: the arrow keys, Home and End move the
// selection, and only the selected option is in the Tab order. With links
// (hrefFor or option hrefs) the arrows move focus and Enter follows the link,
// so the URL stays the state.
export function SegmentedControl<V extends string | number>({
  name,
  label,
  options,
  value,
  onChange,
  hrefFor,
}: Props<V>) {
  const group = useRef<HTMLDivElement>(null);
  const hrefOf = (option: SegmentOption<V>) =>
    option.href ?? hrefFor?.(option.value);
  const links = options.some((option) => hrefOf(option) !== undefined);
  const selected = Math.max(
    0,
    options.findIndex((option) => option.value === value),
  );

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const items = Array.from(
      group.current?.querySelectorAll<HTMLElement>("[data-segment]") ?? [],
    );
    const from = items.indexOf(document.activeElement as HTMLElement);
    if (from < 0) return;
    let to: number;
    if (event.key in NEXT)
      to = (from + NEXT[event.key] + items.length) % items.length;
    else if (event.key === "Home") to = 0;
    else if (event.key === "End") to = items.length - 1;
    else return;
    event.preventDefault();
    items[to].focus();
    if (!links) onChange?.(options[to].value);
  }

  const body = (option: SegmentOption<V>) => (
    <>
      <span>{option.label}</span>
      {option.count !== undefined ? (
        <span className={styles.count}>{formatNumber(option.count)}</span>
      ) : null}
    </>
  );

  return (
    <div
      ref={group}
      role={links ? "group" : "radiogroup"}
      aria-label={label ?? name}
      className={styles.group}
      onKeyDown={onKeyDown}
    >
      {options.map((option, index) => {
        const active = index === selected,
          href = hrefOf(option);
        return href !== undefined ? (
          <Link
            key={String(option.value)}
            href={href}
            data-segment=""
            className={styles.segment}
            aria-current={active ? "true" : undefined}
            tabIndex={active ? 0 : -1}
          >
            {body(option)}
          </Link>
        ) : (
          <button
            key={String(option.value)}
            type="button"
            role="radio"
            data-segment=""
            className={styles.segment}
            aria-checked={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange?.(option.value)}
          >
            {body(option)}
          </button>
        );
      })}
      {links ? null : <input type="hidden" name={name} value={String(value)} />}
    </div>
  );
}
