import { describe, expect, it } from "vitest";
import type { SettingsStatus } from "../../types";
import {
  connectionLabel,
  errorActionMessage,
  getReadiness,
  isAnalysisReady,
  isOnboardingNeeded,
  keyNames,
  readinessCountText,
  statusLabel
} from "./readiness";

describe("settings readiness", () => {
  it("requires public data analysis keys before leaving onboarding and treats Kakao JavaScript as optional", () => {
    expect(isOnboardingNeeded(null)).toBe(true);
    expect(isAnalysisReady(status(["MOIS_EXACT_AGE_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY"]))).toBe(true);
    expect(isOnboardingNeeded(status(["MOIS_EXACT_AGE_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY"]))).toBe(false);
    expect(
      isOnboardingNeeded(status(["MOIS_EXACT_AGE_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY", keyNames.kakaoJs]))
    ).toBe(false);
  });

  it("summarizes required readiness without treating Naver as mandatory", () => {
    expect(readinessCountText(status(["MOIS_EXACT_AGE_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY", keyNames.kakaoJs]))).toBe(
      "필수 연결 2개 중 2개 완료"
    );
  });

  it("does not include Naver in production readiness items", () => {
    const ids = getReadiness(status(["MOIS_EXACT_AGE_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY"])).map((item) => item.id);
    expect(ids).toEqual(["population", "business", "map", "kakao_rest"]);
  });

  it("maps user-facing status and error labels", () => {
    expect(connectionLabel(connection(false, "missing"))).toBe("아직 입력하지 않았어요");
    expect(connectionLabel(connection(true, "failed"))).toBe("확인이 필요해요");
    expect(statusLabel("fixture")).toBe("샘플 데이터");
    expect(errorActionMessage("HTTP 403 Forbidden")).toBe("이 API의 활용 신청 승인을 확인해 주세요.");
    expect(errorActionMessage("SDK timeout")).toBe("잠시 연결이 끊겼어요. 다시 시도해 주세요.");
  });
});

function status(keys: string[]): SettingsStatus {
  const hasExact = keys.includes("MOIS_EXACT_AGE_SERVICE_KEY");
  const hasPopulation = keys.includes("MOIS_POPULATION_SERVICE_KEY");
  const hasSemas = keys.includes("SEMAS_BUSINESS_SERVICE_KEY");
  return {
    data_dir: ".local",
    log_dir: ".local/logs",
    local_server: "http://127.0.0.1:8765",
    kakao_allowed_origin: "http://localhost:8765",
    enable_naver_search: false,
    keys: keys.map((name) => ({
      name,
      configured: true,
      enabled: true,
      masked_value: `${name.slice(0, 4)}********`,
      status: "ok",
      message: name
    })),
    exact_age_api: connection(hasExact, hasExact ? "ok" : "missing"),
    population_api: connection(hasPopulation, hasPopulation ? "ok" : "missing"),
    semas_api: connection(hasSemas, hasSemas ? "ok" : "missing")
  };
}

function connection(
  configured: boolean,
  connection_status: SettingsStatus["exact_age_api"]["connection_status"]
): SettingsStatus["exact_age_api"] {
  return {
    configured,
    credential_valid: configured,
    live_verified: configured && connection_status === "ok",
    connection_status,
    diagnosis: configured ? "live_verified" : "missing_key",
    portal_application_status: "unknown",
    portal_swagger_test: "not_checked",
    used_legacy_fallback: false
  };
}
