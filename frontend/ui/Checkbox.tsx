import { useId, type InputHTMLAttributes, type ReactNode } from "react";
import styles from "./Checkbox.module.css";

// A native checkbox, 16 px and inline with its label.
export function Checkbox({
  label,
  description,
  className,
  id,
  ...rest
}: {
  label: ReactNode;
  description?: ReactNode;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const generated = useId(),
    inputId = id ?? generated,
    descriptionId = description ? `${inputId}-description` : undefined;
  return (
    <label
      htmlFor={inputId}
      className={className ? `${styles.checkbox} ${className}` : styles.checkbox}
    >
      <input
        id={inputId}
        type="checkbox"
        className={styles.box}
        aria-describedby={descriptionId}
        {...rest}
      />
      <span className={styles.text}>
        <span className={styles.label}>{label}</span>
        {description ? (
          <span id={descriptionId} className={styles.description}>
            {description}
          </span>
        ) : null}
      </span>
    </label>
  );
}
