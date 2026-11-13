// Design-system primitives (docs/audits/design-2026-11-13.md §3.3). ui/ imports
// nothing from features/, components/ or app/. Append new exports; don't
// reorder.
export { Button, type ButtonProps } from "./Button";
export { Breadcrumbs, type Crumb } from "./Breadcrumbs";
export { PageHeader } from "./PageHeader";
export { Panel } from "./Panel";
export { Field } from "./Field";
export { Select } from "./Select";
export { TextInput } from "./TextInput";
export { Checkbox } from "./Checkbox";
export { Chip } from "./Chip";
export {
  formatMoney,
  formatNumber,
  formatPercent,
  formatRange,
} from "./format";
export { Tabs, type TabItem } from "./Tabs";
export { SegmentedControl, type SegmentOption } from "./SegmentedControl";
export { WaveSwitcher, WAVES, type Wave } from "./WaveSwitcher";
export { Stat, StatRow } from "./Stat";
export { Disclosure } from "./Disclosure";
export { Skeleton } from "./Skeleton";
export { EmptyState } from "./EmptyState";
export { ErrorState } from "./ErrorState";
export { Sheet } from "./Sheet";
export { ProgressBar, NavigationPending } from "./ProgressBar";
