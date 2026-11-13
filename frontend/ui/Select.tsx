import type { SelectHTMLAttributes } from "react";
import styles from "./Select.module.css";

// A native select with token styling. Wrap it in Field for a label.
export function Select({
  className,
  ...rest
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={className ? `${styles.select} ${className}` : styles.select}
      {...rest}
    />
  );
}
