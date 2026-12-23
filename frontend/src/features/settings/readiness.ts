import type { ApiConnectionStatus, CompletenessStatus, SettingsStatus } from "../../types";

export type ReadinessState = "ready" | "needs_attention" | "optional" | "missing";

export interface ReadinessItem {
  id: "population" | "business" | "map" | "kakao_rest";
  label: string;
  state: ReadinessState;
  configured: boolean;
  description: string;
}

const KEY_NAMES = {
  exactAge: "MOIS_EXACT_AGE_SERVICE_KEY",
  population: "MOIS_POPULATION_SERVICE_KEY",
  semas: "SEMAS_BUSINESS_SERVICE_KEY",
  naverId: "NAVER_CLIENT_ID",
  naverSecret: "NAVER_CLIENT_SECRET",
  kakaoJs: "KAKAO_JAVASCRIPT_KEY",
  kakaoRest: "KAKAO_REST_API_KEY"
} as const;

export function isKeyConfigured(settings: SettingsStatus | null, keyName: string): boolean {
  return Boolean(settings?.keys.find((item) => item.name === keyName)?.configured);
}

function stateForConnection(status: ApiConnectionStatus | undefined, optional = false): ReadinessState {
  if (!status?.configured) return optional ? "optional" : "missing";
  if (status.connection_status === "failed") return "needs_attention";
  return "ready";
}

export function getReadiness(settings: SettingsStatus | null): ReadinessItem[] {
  const exactReady = stateForConnection(settings?.exact_age_api);
  const semasReady = stateForConnection(settings?.semas_api);
  const kakaoConfigured = isKeyConfigured(settings, KEY_NAMES.kakaoJs);
  const kakaoRestConfigured = isKeyConfigured(settings, KEY_NAMES.kakaoRest);

  return [
    {
      id: "population",
      label: "인구 분석",
      state: exactReady,
      configured: Boolean(settings?.exact_age_api.configured),
      description: exactReady === "ready" ? "인구 데이터를 볼 수 있어요" : "공공데이터포털 인증키가 필요해요"
    },
    {
      id: "business",
      label: "업체 분석",
      state: semasReady,
      configured: Boolean(settings?.semas_api.configured),
      description: semasReady === "ready" ? "상가정보를 수집할 수 있어요" : "상가정보 API 승인을 확인해 주세요"
    },
    {
      id: "map",
      label: "지도 표시",
      state: kakaoConfigured ? "ready" : "optional",
      configured: kakaoConfigured,
      description: kakaoConfigured ? "지도에 업체를 표시할 수 있어요" : "선택 항목이에요"
    },
    {
      id: "kakao_rest",
      label: "업체 정보 보완",
      state: kakaoRestConfigured ? "ready" : "optional",
      configured: kakaoRestConfigured,
      description: kakaoRestConfigured ? "전화번호와 지도 정보를 보완할 수 있어요" : "선택 항목이에요"
    }
  ];
}

export function isAnalysisReady(settings: SettingsStatus | null): boolean {
  const readiness = getReadiness(settings);
  return readiness.find((item) => item.id === "population")?.state === "ready"
    && readiness.find((item) => item.id === "business")?.state === "ready";
}

export function isOnboardingNeeded(settings: SettingsStatus | null): boolean {
  if (!settings) return true;
  return !isAnalysisReady(settings);
}

export function readinessSummary(settings: SettingsStatus | null): string {
  const readiness = getReadiness(settings);
  const required = readiness.filter((item) => item.id === "population" || item.id === "business");
  const ready = required.filter((item) => item.state === "ready").length;
  if (ready === required.length) return "분석 준비가 끝났어요";
  if (ready > 0) return "분석 준비가 거의 끝났어요";
  return "데이터 연결을 시작해 볼게요";
}

export function readinessCountText(settings: SettingsStatus | null): string {
  const readiness = getReadiness(settings);
  const required = readiness.filter((item) => item.id === "population" || item.id === "business");
  const ready = required.filter((item) => item.state === "ready").length;
  return `필수 연결 ${required.length}개 중 ${ready}개 완료`;
}

export function connectionLabel(status: ApiConnectionStatus | undefined, optional = false): string {
  if (!status?.configured) return optional ? "선택 항목이에요" : "아직 입력하지 않았어요";
  if (status.connection_status === "ok") return "연결됐어요";
  if (status.connection_status === "failed") return "확인이 필요해요";
  return "연결 확인 전이에요";
}

export function statusLabel(status: CompletenessStatus | string | undefined): string {
  const labels: Record<string, string> = {
    complete: "수집 완료",
    complete_within_exposed_results: "검색 가능 범위 수집",
    partial: "일부 데이터 확인 필요",
    limited: "보조 결과",
    failed: "연결을 확인해 주세요",
    cancelled: "취소됨",
    cached: "저장된 최신 데이터",
    fixture: "샘플 데이터"
  };
  return labels[status || ""] || "확인 전이에요";
}

export function errorActionMessage(message: string): string {
  const lower = message.toLowerCase();
  if (lower.includes("401") || lower.includes("unauthorized")) return "인증키를 확인해 주세요.";
  if (lower.includes("403") || lower.includes("forbidden")) return "이 API의 활용 신청 승인을 확인해 주세요.";
  if (lower.includes("timeout")) return "잠시 연결이 끊겼어요. 다시 시도해 주세요.";
  if (lower.includes("kakao") || lower.includes("origin")) return "Kakao 지도 도메인 등록을 확인해 주세요.";
  return "연결 상태를 확인한 뒤 다시 시도해 주세요.";
}

export const publicDataKeys = [
  KEY_NAMES.exactAge,
  KEY_NAMES.population,
  KEY_NAMES.semas
];

export const keyNames = KEY_NAMES;
