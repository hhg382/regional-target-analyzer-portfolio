import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { AppShell } from "./app/AppShell";
import { ProgressSheet, type BusyKind } from "./components/ProgressSheet";
import { Toast } from "./components/Toast";
import { AnalysisView } from "./features/analysis/AnalysisView";
import { Onboarding } from "./features/onboarding/Onboarding";
import { ResultsView } from "./features/results/ResultsView";
import { SettingsModal } from "./features/settings/SettingsModal";
import { errorActionMessage, isKeyConfigured, isOnboardingNeeded, keyNames } from "./features/settings/readiness";
import type { AnalysisRequest, AnalysisResult, MapBounds, RegionItem, SettingsStatus } from "./types";

const env = import.meta.env as Record<string, string | boolean | undefined>;
const enableDevTools = env.RTA_ENABLE_DEV_TOOLS === "1";

interface ActiveOperation {
  id: string;
  kind: "analysis" | "map_search";
  controller: AbortController;
  startedAt: number;
  cancelling: boolean;
}

export default function App() {
  const [settings, setSettings] = useState<SettingsStatus | null>(null);
  const [sidos, setSidos] = useState<RegionItem[]>([]);
  const [sigungu, setSigungu] = useState<RegionItem[]>([]);
  const [dongs, setDongs] = useState<RegionItem[]>([]);
  const [defaultKeywords, setDefaultKeywords] = useState<string[]>([]);
  const [extendedKeywords, setExtendedKeywords] = useState<string[]>([]);
  const [selectedKeywords, setSelectedKeywords] = useState<string[]>([]);
  const [sido, setSido] = useState("경상북도");
  const [sigunguName, setSigunguName] = useState("경산시");
  const [useExtended, setUseExtended] = useState(true);
  const [useCache, setUseCache] = useState(true);
  const [forceRefresh, setForceRefresh] = useState(false);
  const [includeNaver, setIncludeNaver] = useState(false);
  const [includeSemas, setIncludeSemas] = useState(true);
  const [includeKakao, setIncludeKakao] = useState(true);
  const [dongSelectionMode, setDongSelectionMode] = useState<"all" | "selected">("all");
  const [selectedDongNames, setSelectedDongNames] = useState<string[]>([]);
  const [analysisMode, setAnalysisMode] = useState<"fixture" | "live">("live");
  const [residentCategory, setResidentCategory] = useState<"1" | "2">("1");
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [selectedBusinessId, setSelectedBusinessId] = useState<string | null>(null);
  const [busyKind, setBusyKind] = useState<BusyKind>(null);
  const [progressStartedAt, setProgressStartedAt] = useState<number | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [sampleMode, setSampleMode] = useState(false);
  const [activeOperation, setActiveOperation] = useState<ActiveOperation | null>(null);
  const activeOperationIdRef = useRef<string | null>(null);

  useEffect(() => {
    api.settings().then(setSettings).catch((err) => setError(readableError(err)));
    api.sidos().then(setSidos).catch((err) => setError(readableError(err)));
    api.keywords()
      .then((payload) => {
        setDefaultKeywords(payload.default);
        setExtendedKeywords(payload.extended);
        setSelectedKeywords([...payload.default, ...payload.extended]);
      })
      .catch((err) => setError(readableError(err)));
  }, []);

  useEffect(() => {
    api.sigungu(sido)
      .then((items) => {
        setSigungu(items);
        setSigunguName((current) => (items.some((item) => item.sigungu === current) ? current : items[0]?.sigungu || ""));
      })
      .catch((err) => setError(readableError(err)));
  }, [sido]);

  useEffect(() => {
    if (!sido || !sigunguName) return;
    api.dongs(sido, sigunguName)
      .then((items) => {
        setDongs(items);
        setSelectedDongNames([]);
        setDongSelectionMode("all");
      })
      .catch((err) => setError(readableError(err)));
  }, [sido, sigunguName]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2500);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const regionLabel = `${sido || "지역 선택"} ${sigunguName || ""}`.trim();
  const showOnboarding = isOnboardingNeeded(settings) && !sampleMode;
  const kakaoRestConfigured = isKeyConfigured(settings, keyNames.kakaoRest);
  const enableNaverSearch = Boolean(settings?.enable_naver_search);
  const naverConfigured = isKeyConfigured(settings, keyNames.naverId) && isKeyConfigured(settings, keyNames.naverSecret);
  const dongsForRequest = dongSelectionMode === "all"
    ? dongs.map((item) => item.dong).filter(Boolean)
    : selectedDongNames;
  const busy = busyKind !== null;

  useEffect(() => {
    if (!enableNaverSearch) setIncludeNaver(false);
  }, [enableNaverSearch]);

  const visibleKeywords = useMemo(
    () => [...defaultKeywords, ...(useExtended ? extendedKeywords : [])],
    [defaultKeywords, extendedKeywords, useExtended]
  );

  const runAnalysis = async () => {
    const operation = startOperation("analysis");
    setError(null);
    setSampleMode(false);
    try {
      const payload: AnalysisRequest = {
        sido,
        sigungu: sigunguName,
        dongs: dongsForRequest as string[],
        keywords: selectedKeywords.filter((keyword) => visibleKeywords.includes(keyword)),
        mode: enableDevTools ? analysisMode : "live",
        resident_category: residentCategory,
        use_extended_keywords: useExtended,
        use_cache: forceRefresh ? false : useCache,
        force_refresh: forceRefresh,
        include_naver: enableDevTools && enableNaverSearch ? includeNaver : false,
        include_semas: includeSemas,
        include_kakao: includeKakao
      };
      const next = await api.runAnalysis(payload, {
        operationId: operation.id,
        signal: operation.controller.signal
      });
      if (!isCurrentOperation(operation.id)) return;
      if (isFailedAnalysis(next)) {
        setError(`분석을 완료하지 못했어요. ${analysisFailureMessage(next)}`);
        return;
      }
      setResult(next);
      setSelectedBusinessId(next.businesses[0]?.id || null);
      setToast("분석 결과를 정리했어요.");
    } catch (err) {
      if (isAbortError(err)) return;
      if (!isCurrentOperation(operation.id)) return;
      setError(`분석을 시작하지 못했어요. ${readableError(err)}`);
    } finally {
      stopOperation(operation.id);
    }
  };

  const showSample = () => {
    const sample = sampleResult();
    setSampleMode(true);
    setResult(sample);
    setSelectedBusinessId(sample.businesses[0]?.id || null);
  };

  const searchMapArea = async (bounds: MapBounds) => {
    if (!result) return;
    if (!kakaoRestConfigured) {
      setToast("카카오 REST 키를 연결하면 현재 지도 영역에서 추가 검색할 수 있어요.");
      setSettingsOpen(true);
      return;
    }
    const operation = startOperation("map_search");
    setError(null);
    try {
      const next = await api.searchMapArea({
        base_run_id: result.run_id,
        request: {
          ...result.request,
          include_kakao: true,
          include_naver: enableDevTools && enableNaverSearch ? result.request.include_naver : false
        },
        bounds
      }, {
        operationId: operation.id,
        signal: operation.controller.signal
      });
      if (!isCurrentOperation(operation.id)) return;
      if (isFailedAnalysis(next)) {
        setError(`현재 지도 영역 검색을 완료하지 못했어요. ${analysisFailureMessage(next)}`);
        return;
      }
      setSampleMode(false);
      setResult(next);
      setSelectedBusinessId(next.businesses[0]?.id || null);
      setToast("현재 지도 영역 검색 결과를 저장했어요.");
    } catch (err) {
      if (isAbortError(err)) return;
      if (!isCurrentOperation(operation.id)) return;
      setError(`현재 지도 영역 검색을 완료하지 못했어요. ${readableError(err)}`);
    } finally {
      stopOperation(operation.id);
    }
  };

  const startOperation = (kind: "analysis" | "map_search"): ActiveOperation => {
    const operation: ActiveOperation = {
      id: createOperationId(),
      kind,
      controller: new AbortController(),
      startedAt: Date.now(),
      cancelling: false
    };
    activeOperationIdRef.current = operation.id;
    setActiveOperation(operation);
    startBusy(kind);
    return operation;
  };

  const stopOperation = (operationId: string) => {
    if (!isCurrentOperation(operationId)) return;
    activeOperationIdRef.current = null;
    setActiveOperation(null);
    stopBusy();
  };

  const isCurrentOperation = (operationId: string) => activeOperationIdRef.current === operationId;

  const cancelActiveOperation = async () => {
    const operation = activeOperation;
    if (!operation || operation.cancelling) return;
    setActiveOperation((current) =>
      current?.id === operation.id ? { ...current, cancelling: true } : current
    );
    try {
      const response = await api.cancelAnalysis(operation.id);
      if (response.status === "already_completed") {
        setToast("분석이 이미 완료됐어요.");
        setActiveOperation((current) =>
          current?.id === operation.id ? { ...current, cancelling: false } : current
        );
        return;
      }
      if (response.status === "not_found") {
        setToast("취소할 실행 중인 작업을 찾지 못했어요.");
      } else {
        setToast("분석을 취소했어요.\n다른 지역을 선택할 수 있어요.");
      }
      operation.controller.abort();
      stopOperation(operation.id);
    } catch {
      setToast("취소 요청을 처리하지 못했어요.\n잠시 후 다시 시도해 주세요.");
      setActiveOperation((current) =>
        current?.id === operation.id ? { ...current, cancelling: false } : current
      );
    }
  };

  const startBusy = (kind: Exclude<BusyKind, null>) => {
    setBusyKind(kind);
    setProgressStartedAt(Date.now());
  };

  const stopBusy = () => {
    setBusyKind(null);
    setProgressStartedAt(undefined);
  };

  const updateSettingsBusy = (nextBusy: boolean) => {
    if (nextBusy) startBusy("settings");
    else stopBusy();
  };

  const updateUseExtended = (value: boolean) => {
    setUseExtended(value);
    if (!value) {
      setSelectedKeywords((prev) => prev.filter((keyword) => defaultKeywords.includes(keyword)));
    } else {
      setSelectedKeywords((prev) => Array.from(new Set([...prev, ...extendedKeywords])));
    }
  };

  const clearResult = () => {
    setResult(null);
    setSelectedBusinessId(null);
    setSampleMode(false);
  };

  const changeSido = (value: string) => {
    if (busy) return;
    setSido(value);
    setSigunguName("");
    setDongs([]);
    setSelectedDongNames([]);
    setDongSelectionMode("all");
    clearResult();
  };

  const changeSigungu = (value: string) => {
    if (busy) return;
    setSigunguName(value);
    setDongs([]);
    setSelectedDongNames([]);
    setDongSelectionMode("all");
    clearResult();
  };

  return (
    <AppShell settings={settings} regionLabel={regionLabel} busy={busy} onOpenSettings={() => setSettingsOpen(true)}>
      {error && (
        <div className="error-callout" role="alert">
          <strong>확인이 필요해요</strong>
          <span>{error}</span>
          <button type="button" onClick={() => setSettingsOpen(true)}>설정 열기</button>
        </div>
      )}

      {showOnboarding ? (
        <Onboarding onStart={() => setSettingsOpen(true)} onSample={showSample} />
      ) : (
        <div className="content-grid">
          <AnalysisView
            sidos={sidos}
            sigungu={sigungu}
            dongs={dongs}
            sido={sido}
            sigunguName={sigunguName}
            selectedKeywords={selectedKeywords}
            defaultKeywords={defaultKeywords}
            extendedKeywords={extendedKeywords}
            useExtended={useExtended}
            useCache={useCache}
            forceRefresh={forceRefresh}
            includeNaver={includeNaver}
            includeSemas={includeSemas}
            includeKakao={includeKakao}
            kakaoRestConfigured={kakaoRestConfigured}
            naverConfigured={naverConfigured}
            enableNaverSearch={enableNaverSearch}
            dongSelectionMode={dongSelectionMode}
            selectedDongNames={selectedDongNames}
            residentCategory={residentCategory}
            analysisMode={analysisMode}
            enableDevTools={enableDevTools}
            busy={busy}
            onSidoChange={changeSido}
            onSigunguChange={changeSigungu}
            onDongSelectionModeChange={setDongSelectionMode}
            onSelectedDongNamesChange={setSelectedDongNames}
            onKeywordToggle={(keyword) =>
              setSelectedKeywords((prev) =>
                prev.includes(keyword) ? prev.filter((item) => item !== keyword) : [...prev, keyword]
              )
            }
            onSelectAllKeywords={() => setSelectedKeywords(visibleKeywords)}
            onResetKeywords={() => setSelectedKeywords([])}
            onUseExtendedChange={updateUseExtended}
            onUseCacheChange={setUseCache}
            onForceRefreshChange={(value) => {
              setForceRefresh(value);
              if (value) setUseCache(false);
            }}
            onIncludeNaverChange={setIncludeNaver}
            onIncludeSemasChange={setIncludeSemas}
            onIncludeKakaoChange={setIncludeKakao}
            onResidentCategoryChange={setResidentCategory}
            onAnalysisModeChange={setAnalysisMode}
            onRun={runAnalysis}
          />
          <ResultsView
            result={result}
            selectedBusinessId={selectedBusinessId}
            onSelectBusiness={setSelectedBusinessId}
            sampleMode={sampleMode || result?.request.mode === "fixture"}
            onToast={setToast}
            onSearchMapArea={result && !sampleMode ? searchMapArea : undefined}
            mapSearchBusy={busyKind === "map_search"}
            enableDevTools={enableDevTools}
          />
        </div>
      )}

      <SettingsModal
        open={settingsOpen}
        settings={settings}
        busy={busy}
        onClose={() => setSettingsOpen(false)}
        onSettingsChange={setSettings}
        onBusyChange={updateSettingsBusy}
        onToast={setToast}
        onError={(message) => setError(readableError(message))}
      />
      <ProgressSheet
        open={busy}
        kind={busyKind}
        startedAt={progressStartedAt}
        cancelling={activeOperation?.cancelling}
        onCancel={activeOperation ? cancelActiveOperation : undefined}
      />
      <Toast message={toast} />
    </AppShell>
  );
}

function createOperationId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const random = crypto.getRandomValues(new Uint8Array(1))[0] & 15;
    const value = char === "x" ? random : (random & 3) | 8;
    return value.toString(16);
  });
}

function isAbortError(error: unknown) {
  return error instanceof DOMException && error.name === "AbortError";
}

function readableError(error: unknown) {
  const message = error instanceof Error ? error.message : String(error);
  return errorActionMessage(message);
}

function isFailedAnalysis(result: AnalysisResult): boolean {
  return result.summary.completeness_status === "failed"
    || result.steps.some((step) => step.status === "failed" && step.error_code === "ANALYSIS_FAILED");
}

function analysisFailureMessage(result: AnalysisResult): string {
  const failure = result.steps.find((step) => step.status === "failed");
  const detail = failure?.error_message || failure?.message || failure?.error_code || result.summary.completeness_status;
  return errorActionMessage(detail);
}

function sampleResult(): AnalysisResult {
  return {
    run_id: "sample",
    request: {
      sido: "경상북도",
      sigungu: "경산시",
      dongs: ["서부2동", "하양읍", "진량읍"],
      keywords: ["오토바이", "전기스쿠터"],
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
      total_population: 107900,
      total_20_64: 68800,
      total_65_plus: 24600,
      senior_ratio: 24600 / 107900,
      business_count: 2,
      unresolved_business_count: 0,
      api_call_count: 0,
      data_reference_date: "가상 데이터",
      completeness_status: "fixture"
    },
    population: [
      samplePopulation("하양읍", 42000, 27000, 9300),
      samplePopulation("진량읍", 37500, 24100, 8200),
      samplePopulation("서부2동", 28400, 17700, 7100)
    ],
    businesses: [
      sampleBusiness("sample-1", "예시A모터스", "하양읍", "오토바이", 35.913, 128.82, null),
      sampleBusiness("sample-2", "예시E 전기스쿠터", "서부2동", "전기스쿠터", 35.825, 128.741, null, ["SEMAS", "KAKAO"])
    ],
    steps: [
      sampleStep("행정동 성별 연령별 주민등록 인구", "POPULATION", 3),
      sampleStep("소상공인 상가정보", "SEMAS", 2),
      sampleStep("카카오 장소 검색", "KAKAO", 1)
    ],
    created_at: new Date().toISOString()
  };
}

function samplePopulation(dong: string, total: number, working: number, seniors: number) {
  return {
    sido: "경상북도",
    sigungu: "경산시",
    dong,
    admin_code: dong,
    reference_month: "샘플",
    male_20_64: Math.round(working * 0.5),
    female_20_64: Math.round(working * 0.5),
    male_65_plus: Math.round(seniors * 0.43),
    female_65_plus: Math.round(seniors * 0.57),
    male_total: Math.round(total * 0.49),
    female_total: Math.round(total * 0.51),
    total_population: total,
    completeness_status: "fixture" as const,
    exact_age_split_available: true
  };
}

function sampleBusiness(
  id: string,
  name: string,
  dong: string,
  keyword: string,
  latitude: number,
  longitude: number,
  phone: string | null,
  sources: string[] = ["SEMAS"]
) {
  return {
    id,
    name,
    road_address: `경북 경산시 ${dong} 샘플로 1`,
    admin_dong_name: dong,
    category_small: "오토바이판매",
    latitude,
    longitude,
    phone,
    sources,
    searched_keyword: keyword,
    matched_keyword: keyword,
    mapping_status: "confirmed_by_source" as const
  };
}

function sampleStep(name: string, source: string, count: number) {
  return {
    name,
    source,
    status: "fixture" as const,
    requested_count: count,
    collected_count: count,
    saved_count: count,
    failed_count: 0,
    page_count: 1,
    retry_count: 0,
    completeness: "fixture" as const,
    message: "가상 데이터이며 실제 통계·업체 정보가 아닙니다."
  };
}
