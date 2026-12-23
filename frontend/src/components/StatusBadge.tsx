import type { ReactNode } from "react";

interface StatusBadgeProps {
  tone?: "ready" | "attention" | "optional" | "missing" | "sample" | "neutral";
  children: ReactNode;
}

export function StatusBadge({ tone = "neutral", children }: StatusBadgeProps) {
  return <span className={`status-badge status-${tone}`}>{children}</span>;
}
