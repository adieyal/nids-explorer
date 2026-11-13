import {
  Children,
  cloneElement,
  isValidElement,
  useId,
  type ReactElement,
  type ReactNode,
} from "react";
import styles from "./Field.module.css";

type ControlProps = {
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean | "true" | "false";
};

// A labelled form control. The single child (Select, TextInput or a native
// control) receives the id, aria-describedby for the hint and error, and
// aria-invalid when there is an error.
export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  children: ReactElement<ControlProps>;
}) {
  const generated = useId();
  const control = Children.only(children);
  if (!isValidElement<ControlProps>(control))
    throw new Error("Field needs one control element as its child");
  const id = control.props.id ?? generated,
    hintId = hint ? `${id}-hint` : undefined,
    errorId = error ? `${id}-error` : undefined;
  const describedBy =
    [control.props["aria-describedby"], hintId, errorId]
      .filter(Boolean)
      .join(" ") || undefined;
  return (
    <div className={styles.field} data-invalid={error ? "true" : undefined}>
      <label htmlFor={id} className={styles.label}>
        {label}
      </label>
      {cloneElement(control, {
        id,
        "aria-describedby": describedBy,
        "aria-invalid": error ? true : control.props["aria-invalid"],
      })}
      {hint ? (
        <p id={hintId} className={styles.hint}>
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className={styles.error}>
          {error}
        </p>
      ) : null}
    </div>
  );
}
