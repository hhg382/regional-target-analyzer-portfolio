import type { ButtonHTMLAttributes, ReactNode } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "medium" | "small" | "icon";
  icon?: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "medium",
  icon,
  children,
  className = "",
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`button button-${variant} button-${size} ${className}`.trim()}
      {...props}
    >
      {icon}
      {children}
    </button>
  );
}
