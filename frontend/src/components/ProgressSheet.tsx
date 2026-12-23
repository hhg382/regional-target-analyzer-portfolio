import { useEffect, useState } from "react";
import { Button } from "./Button";

export type BusyKind = "analysis" | "map_search" | "settings" | null;

const progressCopy: Record<Exclude<BusyKind, null>, {
  title: string;
  description: string;
  ariaLabel: string;
  ariaValueText: string;
  targets: string[];
}> = {
  analysis: {
    title: "지역 데이터를 분석하고 있어요",
    description: "인구와 관련 업체를 함께 확인하고 있어요.",
    ariaLabel: "분석 진행 중",
    ariaValueText: "데이터를 불러오고 있어요",
    targets: ["인구", "상가정보", "카카오 장소", "중복 정리"]
  },
  map_search: {
    title: "현재 지도 영역을 검색하고 있어요",
    description: "새로운 업체를 확인하고 기존 결과와 합치고 있어요.",
    ariaLabel: "지도 영역 검색 진행 중",
    ariaValueText: "지도 영역 업체를 확인하고 있어요",
    targets: ["지도 영역", "카카오 장소", "중복 정리", "업체 목록"]
  },
  settings: {
    title: "연결 상태를 확인하고 있어요",
    description: "입력한 키가 정상적으로 동작하는지 확인하고 있어요.",
    ariaLabel: "연결 상태 확인 진행 중",
    ariaValueText: "API 연결 상태를 확인하고 있어요",
    targets: ["API 키", "인증 상태", "연결 테스트"]
  }
};

interface ProgressSheetProps {
  open: boolean;
  kind: BusyKind;
  startedAt?: number;
  cancelling?: boolean;
  onCancel?: () => void;
}

export function ProgressSheet({ open, kind, startedAt, cancelling = false, onCancel }: ProgressSheetProps) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!open) return;

    setNow(Date.now());
    const timer = window.setInterval(() => {
      setNow(Date.now());
    }, 1000);

    return () => window.clearInterval(timer);
  }, [open, startedAt]);

  if (!open || !kind) return null;

  const copy = progressCopy[kind];
  const elapsed = startedAt != null ? Math.max(0, Math.floor((now - startedAt) / 1000)) : 0;
  const longNotice = getLongLoadingNotice(elapsed);
  const canCancel = kind === "analysis" || kind === "map_search";
  const cancelLabel = kind === "map_search" ? "검색 취소" : "분석 취소";

  return (
    <div className="progress-sheet" role="status" aria-live="polite" aria-busy="true">
      <div className="progress-panel" aria-label={copy.title}>
        <div className="progress-copy">
          <span className="eyebrow">처리 중</span>
          <strong>{copy.title}</strong>
          <p>{copy.description}</p>
        </div>

        <div
          className="progress-bar"
          role="progressbar"
          aria-label={copy.ariaLabel}
          aria-valuetext={copy.ariaValueText}
        >
          <span className="progress-bar-indicator" />
        </div>

        <div className="progress-time">
          <strong>{formatElapsedTime(elapsed)} 동안 확인하고 있어요</strong>
          <span>{getTimedGuidance(elapsed)}</span>
        </div>

        <div className="progress-targets" aria-label="확인 대상">
          {copy.targets.map((target) => (
            <span key={target}>{target}</span>
          ))}
        </div>

        <p className="progress-note">
          {longNotice || "응답이 도착하면 자동으로 결과 화면으로 넘어가요."}
        </p>

        {canCancel && (
          <div className="progress-actions">
            <p className="progress-note">지역을 바꾸려면 분석을 취소해 주세요.</p>
            <Button variant="secondary" size="small" onClick={onCancel} disabled={cancelling}>
              {cancelling ? "취소하고 있어요" : cancelLabel}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

export function formatElapsedTime(seconds: number): string {
  const safeSeconds = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(safeSeconds / 60);
  const remainingSeconds = safeSeconds % 60;

  if (minutes === 0) return `${remainingSeconds}초`;
  return `${minutes}분 ${remainingSeconds}초`;
}

export function getTimedGuidance(seconds: number): string {
  if (seconds >= 60) return "선택한 지역이나 키워드가 많으면 조금 더 걸릴 수 있어요.";
  if (seconds >= 45) return "주소와 행정동 정보를 연결하고 있어요.";
  if (seconds >= 25) return "여러 출처의 중복 업체를 정리하고 있어요.";
  if (seconds >= 10) return "선택한 지역의 업체를 확인하고 있어요.";
  return "인구 데이터를 불러오고 있어요.";
}

export function getLongLoadingNotice(seconds: number): string | null {
  if (seconds >= 120) return "데이터 제공 기관의 응답이 평소보다 늦어요.\n조금만 더 기다려 주세요.";
  if (seconds >= 60) return "분석은 계속 진행 중이에요. 창을 닫지 말아 주세요.";
  if (seconds >= 30) return "지역과 키워드가 많을수록 시간이 더 걸릴 수 있어요.";
  return null;
}
