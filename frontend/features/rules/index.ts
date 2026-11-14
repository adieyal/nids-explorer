// The rule editor (docs/design/phase5.md §9.2): the CodeMirror editor that
// P5-8's concept form reuses in definition mode, the check panel, the save
// forms and the rules page's interactive part.
export {
  checkDefinition,
  checkRule,
  type DefinitionCheck,
  type Diagnostic,
  type RuleCheck,
} from "./api";
export { ruleText } from "./params";
export { RuleCheckPanel } from "./components/RuleCheckPanel";
export { RuleEditor, type RuleEditorProps } from "./components/RuleEditor";
export { RuleWorkbench } from "./components/RuleWorkbench";
