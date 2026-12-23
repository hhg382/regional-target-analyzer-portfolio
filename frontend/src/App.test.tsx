import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { AnalysisResult, SettingsStatus } from "./types";

const readySettings: SettingsStatus = makeSettings({
  keys: [
    "MOIS_EXACT_AGE_SERVICE_KEY",
    "MOIS_POPULATION_SERVICE_KEY",
    "SEMAS_BUSINESS_SERVICE_KEY",
    "KAKAO_JAVASCRIPT_KEY",
    "KAKAO_REST_API_KEY"
  ]
});

const emptySettings: SettingsStatus = makeSettings({ keys: [], configured: false, connection_status: "missing" });
const requiredOnlySettings: SettingsStatus = makeSettings({
  keys: ["MOIS_EXACT_AGE_SERVICE_KEY", "MOIS_POPULATION_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY"]
});

function jsonResponse(payload: unknown) {
  return Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
}

interface FetchMockOptions {
  analysisResponse?: () => Promise<Response>;
  settingsTestResponse?: () => Promise<Response>;
}

function createFetchMock(settings: SettingsStatus = readySettings, options: FetchMockOptions = {}) {
  const savedPayloads: Record<string, unknown>[] = [];
  const analysisPayloads: Record<string, unknown>[] = [];
  const analysisInits: RequestInit[] = [];
  const cancelOperations: string[] = [];
  const deletedKeys: string[] = [];
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = init?.method || "GET";

    if (url === "/api/settings" && method === "GET") return jsonResponse(settings);
    if (url === "/api/settings" && method === "PUT") {
      savedPayloads.push(JSON.parse(String(init?.body || "{}")));
      return jsonResponse(readySettings);
    }
    if (url === "/api/settings/test" && method === "POST") {
      return options.settingsTestResponse ? options.settingsTestResponse() : jsonResponse(readySettings);
    }
    if (url.startsWith("/api/settings/") && method === "DELETE") {
      deletedKeys.push(decodeURIComponent(url.replace("/api/settings/", "")));
      return jsonResponse(emptySettings);
    }
    if (url === "/api/regions/sidos") return jsonResponse([{ sido: "경상북도" }]);
    if (url.startsWith("/api/regions/sigungu")) {
      return jsonResponse([{ sido: "경상북도", sigungu: "경산시" }]);
    }
    if (url.startsWith("/api/regions/dongs")) {
      return jsonResponse([
        { sido: "경상북도", sigungu: "경산시", dong: "서부2동", admin_code: "47290520" },
        { sido: "경상북도", sigungu: "경산시", dong: "하양읍", admin_code: "47290250" }
      ]);
    }
    if (url === "/api/keywords") return jsonResponse({ default: ["오토바이"], extended: ["전기스쿠터"] });
    if (url === "/api/map/kakao-key") return jsonResponse({ configured: false, javascriptKey: "" });
    if (url === "/api/analysis" && method === "POST") {
      analysisPayloads.push(JSON.parse(String(init?.body || "{}")));
      analysisInits.push(init || {});
      return options.analysisResponse ? options.analysisResponse() : jsonResponse(sampleResult());
    }
    if (url.startsWith("/api/analysis/operations/") && url.endsWith("/cancel") && method === "POST") {
      cancelOperations.push(decodeURIComponent(url.replace("/api/analysis/operations/", "").replace("/cancel", "")));
      return jsonResponse({ status: "cancelling" });
    }

    return Promise.reject(new Error(`Unexpected ${method} ${url}`));
  });
  return { fetchMock, savedPayloads, analysisPayloads, analysisInits, cancelOperations, deletedKeys };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((promiseResolve, promiseReject) => {
    resolve = promiseResolve;
    reject = promiseReject;
  });
  return { promise, resolve, reject };
}

describe("App redesign workflow", () => {
  beforeEach(() => {
    vi.stubGlobal("navigator", {
      clipboard: {
        readText: vi.fn().mockResolvedValue("clipboard-key"),
        writeText: vi.fn().mockResolvedValue(undefined)
      }
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows onboarding when required API setup is missing", async () => {
    const { fetchMock } = createFetchMock(emptySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    expect(await screen.findByRole("heading", { name: "지역별 영업 기회를 찾아볼까요?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "시작하기" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "샘플 화면 둘러보기" })).toBeInTheDocument();
  });

  it("keeps one primary analysis action and hides development settings by default", async () => {
    const { fetchMock } = createFetchMock(readySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    expect(await screen.findByRole("heading", { name: "어느 지역의 영업 기회를 볼까요?" })).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "이 지역 분석하기" })).toHaveLength(1);
    expect(screen.queryByText("개발 설정")).not.toBeInTheDocument();
    expect(screen.queryByText("저장된 최신 데이터 사용")).not.toBeInTheDocument();
    expect(screen.queryByText("데이터 새로 수집")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("개발용 데이터 모드")).not.toBeInTheDocument();
  });

  it("saves one public data key to all required backend fields without rendering stored secrets", async () => {
    const { fetchMock, savedPayloads } = createFetchMock(emptySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "시작하기" }));
    const publicInput = await screen.findByLabelText("공공데이터포털 인증키");
    expect(publicInput).toHaveAttribute("type", "password");

    fireEvent.change(publicInput, { target: { value: "same-public-data-key" } });
    fireEvent.click(screen.getByRole("button", { name: "공공데이터포털 인증키 보기" }));
    expect(publicInput).toHaveAttribute("type", "text");
    fireEvent.click(screen.getByRole("button", { name: "저장하고 연결 확인" }));

    await waitFor(() =>
      expect(savedPayloads).toContainEqual({
        mois_exact_age_service_key: "same-public-data-key",
        mois_population_service_key: "same-public-data-key",
        semas_business_service_key: "same-public-data-key"
      })
    );
    await waitFor(() => expect(screen.queryByDisplayValue("same-public-data-key")).not.toBeInTheDocument());
    expect(document.body).not.toHaveTextContent("same-public-data-key");
  });

  it("does not show Naver setup in the default production settings flow", async () => {
    const { fetchMock } = createFetchMock(emptySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "시작하기" }));

    expect(screen.getByRole("button", { name: "저장하고 연결 확인" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "저장하고 확인" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "저장" })).toHaveLength(1);
    expect(screen.queryByText("Naver")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Client ID")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Client Secret")).not.toBeInTheDocument();
  });

  it("does not delete settings when an empty public data input is saved", async () => {
    const { fetchMock, savedPayloads, deletedKeys } = createFetchMock(emptySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "시작하기" }));
    fireEvent.click(await screen.findByRole("button", { name: "저장하고 연결 확인" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/settings/test", { method: "POST" }));
    expect(savedPayloads).toHaveLength(0);
    expect(deletedKeys).toHaveLength(0);
  });

  it("shows and removes the analysis loading panel for successful requests", async () => {
    const pendingAnalysis = deferred<Response>();
    const { fetchMock } = createFetchMock(readySettings, { analysisResponse: () => pendingAnalysis.promise });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "이 지역 분석하기" }));

    expect(await screen.findByRole("status")).toHaveTextContent("지역 데이터를 분석하고 있어요");
    expect(screen.getByRole("main")).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("progressbar", { name: "분석 진행 중" })).toBeInTheDocument();

    pendingAnalysis.resolve(new Response(JSON.stringify(sampleResult()), { status: 200 }));

    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).toBeInTheDocument();
  });

  it("sends an operation ID and cancels the active backend analysis", async () => {
    const pendingAnalysis = deferred<Response>();
    const { fetchMock, analysisInits, cancelOperations } = createFetchMock(readySettings, {
      analysisResponse: () => pendingAnalysis.promise
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "이 지역 분석하기" }));
    expect(await screen.findByRole("status")).toHaveTextContent("지역 데이터를 분석하고 있어요");

    const operationId = (analysisInits[0].headers as Record<string, string>)["X-RTA-Operation-ID"];
    expect(operationId).toMatch(/^[0-9a-f-]{36}$/);
    expect(analysisInits[0].signal).toBeInstanceOf(AbortSignal);

    fireEvent.click(screen.getByRole("button", { name: "분석 취소" }));

    await waitFor(() => expect(cancelOperations).toEqual([operationId]));
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    expect((analysisInits[0].signal as AbortSignal).aborted).toBe(true);
    expect(await screen.findByText(/분석을 취소했어요/)).toBeInTheDocument();
  });

  it("removes the analysis loading panel when requests fail", async () => {
    const pendingAnalysis = deferred<Response>();
    const { fetchMock } = createFetchMock(readySettings, { analysisResponse: () => pendingAnalysis.promise });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "이 지역 분석하기" }));
    expect(await screen.findByRole("status")).toHaveTextContent("지역 데이터를 분석하고 있어요");

    pendingAnalysis.reject(new Error("network down"));

    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    expect(await screen.findByRole("alert")).toHaveTextContent("분석을 시작하지 못했어요");
  });

  it("does not treat persisted failed analysis responses as successful results", async () => {
    const { fetchMock } = createFetchMock(readySettings, {
      analysisResponse: () => jsonResponse(failedResult())
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "이 지역 분석하기" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("분석을 완료하지 못했어요");
    expect(screen.queryByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).not.toBeInTheDocument();
    expect(screen.queryByText("분석 결과를 정리했어요.")).not.toBeInTheDocument();
  });


  it("shows dedicated settings loading copy while checking saved keys", async () => {
    const pendingSettingsTest = deferred<Response>();
    const { fetchMock } = createFetchMock(emptySettings, { settingsTestResponse: () => pendingSettingsTest.promise });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "시작하기" }));
    fireEvent.click(await screen.findByRole("button", { name: "저장하고 연결 확인" }));

    expect(await screen.findByRole("status")).toHaveTextContent("연결 상태를 확인하고 있어요");
    expect(screen.getByRole("progressbar", { name: "연결 상태 확인 진행 중" })).toBeInTheDocument();

    pendingSettingsTest.resolve(new Response(JSON.stringify(readySettings), { status: 200 }));

    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  });

  it("renders compact results after analysis", async () => {
    const { fetchMock } = createFetchMock(readySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "이 지역 분석하기" }));

    expect(await screen.findByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).toBeInTheDocument();
    const metrics = within(screen.getByLabelText("핵심 요약")).getAllByRole("article");
    expect(metrics).toHaveLength(4);
    expect(screen.getByRole("heading", { name: "읍면동 타깃 우선순위" })).toBeInTheDocument();
    expect(screen.getByText("샘플 화면이에요. 실제 분석 결과가 아니에요.")).toBeInTheDocument();
  });

  it("sends only selected administrative dongs in analysis requests", async () => {
    const { fetchMock, analysisPayloads } = createFetchMock(readySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await screen.findByRole("heading", { name: "어느 지역의 영업 기회를 볼까요?" });
    fireEvent.click(screen.getByRole("button", { name: "특정 읍면동 선택" }));
    fireEvent.click(await screen.findByLabelText("서부2동"));
    fireEvent.click(screen.getByRole("button", { name: "이 지역 분석하기" }));

    await waitFor(() => expect(analysisPayloads).toHaveLength(1));
    expect(analysisPayloads[0]).toMatchObject({
      dongs: ["서부2동"],
      keywords: ["오토바이", "전기스쿠터"],
      use_extended_keywords: true,
      use_cache: true,
      force_refresh: false,
      include_kakao: true,
      include_naver: false,
      include_semas: true
    });
  });

  it("auto applies recommended defaults even when optional keys are missing", async () => {
    const { fetchMock, analysisPayloads } = createFetchMock(requiredOnlySettings);
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "이 지역 분석하기" }));

    await waitFor(() => expect(analysisPayloads).toHaveLength(1));
    expect(analysisPayloads[0]).toMatchObject({
      dongs: ["서부2동", "하양읍"],
      keywords: ["오토바이", "전기스쿠터"],
      mode: "live",
      resident_category: "1",
      use_extended_keywords: true,
      use_cache: true,
      force_refresh: false,
      include_naver: false,
      include_semas: true,
      include_kakao: true
    });
  });
});

function makeSettings({
  keys,
  configured = true,
  connection_status = "ok"
}: {
  keys: string[];
  configured?: boolean;
  connection_status?: SettingsStatus["exact_age_api"]["connection_status"];
}): SettingsStatus {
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
    exact_age_api: connection(configured, connection_status),
    population_api: connection(configured, connection_status),
    semas_api: connection(configured, connection_status)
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

function sampleResult(): AnalysisResult {
  return {
    run_id: "test-run",
    request: {
      sido: "경상북도",
      sigungu: "경산시",
      dongs: ["서부2동", "하양읍"],
      keywords: ["오토바이"],
      mode: "fixture",
      resident_category: "1",
      use_extended_keywords: false,
      use_cache: true,
      force_refresh: false,
      include_naver: false,
      include_semas: true,
      include_kakao: true
    },
    summary: {
      total_population: 3000,
      total_20_64: 1700,
      total_65_plus: 600,
      senior_ratio: 0.2,
      business_count: 2,
      unresolved_business_count: 0,
      api_call_count: 1,
      data_reference_date: "2026-03",
      completeness_status: "fixture"
    },
    population: [
      population("서부2동", 1000, 300, 350, 100, 120),
      population("하양읍", 2000, 520, 530, 170, 210)
    ],
    businesses: [
      business("b1", "예시A모터스", "서부2동"),
      business("b2", "하양 스쿠터", "하양읍")
    ],
    steps: [
      {
        name: "소상공인 상가정보",
        source: "SEMAS",
        status: "fixture",
        requested_count: 2,
        collected_count: 2,
        saved_count: 2,
        failed_count: 0,
        page_count: 1,
        retry_count: 0,
        completeness: "fixture"
      }
    ],
    created_at: "2026-06-14T00:00:00Z"
  };
}

function failedResult(): AnalysisResult {
  return {
    ...sampleResult(),
    run_id: "failed-run",
    summary: {
      total_population: 0,
      total_20_64: 0,
      total_65_plus: 0,
      senior_ratio: 0,
      business_count: 0,
      unresolved_business_count: 0,
      api_call_count: 0,
      data_reference_date: null,
      completeness_status: "failed"
    },
    population: [],
    businesses: [],
    steps: [
      {
        name: "분석 실행",
        source: "SYSTEM",
        status: "failed",
        requested_count: 0,
        collected_count: 0,
        saved_count: 0,
        failed_count: 0,
        page_count: 0,
        retry_count: 0,
        error_code: "ANALYSIS_FAILED",
        error_message: "forced failure"
      }
    ]
  };
}

function population(
  dong: string,
  total_population: number,
  male_20_64: number,
  female_20_64: number,
  male_65_plus: number,
  female_65_plus: number
): AnalysisResult["population"][number] {
  return {
    sido: "경상북도",
    sigungu: "경산시",
    dong,
    admin_code: dong,
    reference_month: "2026-03",
    male_20_64,
    female_20_64,
    male_65_plus,
    female_65_plus,
    male_total: Math.round(total_population * 0.49),
    female_total: Math.round(total_population * 0.51),
    total_population,
    completeness_status: "fixture",
    exact_age_split_available: true
  };
}

function business(id: string, name: string, dong: string): AnalysisResult["businesses"][number] {
  return {
    id,
    name,
    road_address: `경북 경산시 ${dong} 테스트로 1`,
    admin_dong_name: dong,
    category_small: "오토바이판매",
    latitude: 35.825,
    longitude: 128.741,
    phone: "000-000-0000",
    sources: ["SEMAS"],
    searched_keyword: "오토바이",
    matched_keyword: "오토바이",
    mapping_status: "confirmed_by_source"
  };
}
