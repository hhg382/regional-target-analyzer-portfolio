import type { AnalysisRequest, AnalysisResult, MapAreaSearchRequest, RegionItem, SettingsStatus } from "./types";

const jsonHeaders = { "Content-Type": "application/json" };

interface OperationRequestOptions {
  operationId: string;
  signal: AbortSignal;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  settings: () => request<SettingsStatus>("/api/settings"),
  saveSettings: (payload: Record<string, unknown>) =>
    request<SettingsStatus>("/api/settings", {
      method: "PUT",
      headers: jsonHeaders,
      body: JSON.stringify(payload)
    }),
  deleteSetting: (key: string) => request<SettingsStatus>(`/api/settings/${encodeURIComponent(key)}`, { method: "DELETE" }),
  testSettings: () => request<SettingsStatus>("/api/settings/test", { method: "POST" }),
  testApiSetting: (apiName: "exact_age_api" | "population_api" | "semas_api") =>
    request<SettingsStatus>(`/api/settings/test/${apiName}`, { method: "POST" }),
  keywords: () => request<{ default: string[]; extended: string[] }>("/api/keywords"),
  sidos: () => request<RegionItem[]>("/api/regions/sidos"),
  sigungu: (sido: string) => request<RegionItem[]>(`/api/regions/sigungu?sido=${encodeURIComponent(sido)}`),
  dongs: (sido: string, sigungu: string) =>
    request<RegionItem[]>(
      `/api/regions/dongs?sido=${encodeURIComponent(sido)}&sigungu=${encodeURIComponent(sigungu)}`
    ),
  runAnalysis: (payload: AnalysisRequest, options?: OperationRequestOptions) =>
    request<AnalysisResult>("/api/analysis", {
      method: "POST",
      headers: operationHeaders(options),
      body: JSON.stringify(payload),
      signal: options?.signal
    }),
  searchMapArea: (payload: MapAreaSearchRequest, options?: OperationRequestOptions) =>
    request<AnalysisResult>("/api/analysis/map-area-search", {
      method: "POST",
      headers: operationHeaders(options),
      body: JSON.stringify(payload),
      signal: options?.signal
    }),
  cancelAnalysis: (operationId: string) =>
    request<{ status: "cancelling" | "already_completed" | "not_found" | "already_cancelling" }>(
      `/api/analysis/operations/${encodeURIComponent(operationId)}/cancel`,
      { method: "POST" }
    ),
  kakaoKey: () => request<{ configured: boolean; javascriptKey: string }>("/api/map/kakao-key")
};

function operationHeaders(options?: OperationRequestOptions) {
  if (!options) return jsonHeaders;
  return {
    ...jsonHeaders,
    "X-RTA-Operation-ID": options.operationId
  };
}
