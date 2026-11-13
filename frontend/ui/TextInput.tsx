import type { InputHTMLAttributes } from "react";
import styles from "./TextInput.module.css";

// A native text-like input (text, search, number…) with token styling. Wrap it
// in Field for a label.
export function TextInput({
  className,
  type = "text",
  ...rest
}: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      type={type}
      className={className ? `${styles.input} ${className}` : styles.input}
      {...rest}
    />
  );
}
