import { Settings } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "../components/Button";
import { StatusBadge } from "../components/StatusBadge";
import type { SettingsStatus } from "../types";
import { getReadiness, readinessSummary } from "../features/settings/readiness";

interface AppShellProps {
  settings: SettingsStatus | null;
  regionLabel: string;
  busy?: boolean;
  onOpenSettings: () => void;
  children: ReactNode;
}

export function AppShell({ settings, regionLabel, busy, onOpenSettings, children }: AppShellProps) {
  const readiness = getReadiness(settings);
  const hasAttention = readiness.some((item) => item.state === "missing" || item.state === "needs_attention");

  return (
    <main className="app-shell" aria-busy={busy || undefined}>
      <header className="app-header">
        <div className="brand-lockup">
          <span>Regional Target Analyzer</span>
          <strong>지역별 영업 타깃 분석 도구</strong>
        </div>
        <div className="header-meta" aria-label="현재 상태">
          <span>{regionLabel}</span>
          <StatusBadge tone={hasAttention ? "attention" : "ready"}>
            {readinessSummary(settings)}
          </StatusBadge>
        </div>
        <Button
          variant="secondary"
          size="small"
          icon={<Settings aria-hidden="true" />}
          onClick={onOpenSettings}
        >
          설정
        </Button>
      </header>
      {children}
    </main>
  );
}
