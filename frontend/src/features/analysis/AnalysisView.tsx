import { ChevronDown, Play, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { Button } from "../../components/Button";
import { SelectField } from "../../components/SelectField";
import type { RegionItem } from "../../types";

interface AnalysisViewProps {
  sidos: RegionItem[];
  sigungu: RegionItem[];
  dongs: RegionItem[];
  sido: string;
  sigunguName: string;
  selectedKeywords: string[];
  defaultKeywords: string[];
  extendedKeywords: string[];
  useExtended: boolean;
  useCache: boolean;
  forceRefresh: boolean;
  includeNaver: boolean;
  includeSemas: boolean;
  includeKakao: boolean;
  kakaoRestConfigured: boolean;
  naverConfigured: boolean;
  enableNaverSearch: boolean;
  dongSelectionMode: "all" | "selected";
  selectedDongNames: string[];
  residentCategory: "1" | "2";
  analysisMode: "fixture" | "live";
  enableDevTools: boolean;
  busy: boolean;
  onSidoChange: (value: string) => void;
  onSigunguChange: (value: string) => void;
  onDongSelectionModeChange: (value: "all" | "selected") => void;
  onSelectedDongNamesChange: (value: string[]) => void;
  onKeywordToggle: (keyword: string) => void;
  onSelectAllKeywords: () => void;
  onResetKeywords: () => void;
  onUseExtendedChange: (value: boolean) => void;
  onUseCacheChange: (value: boolean) => void;
  onForceRefreshChange: (value: boolean) => void;
  onIncludeNaverChange: (value: boolean) => void;
  onIncludeSemasChange: (value: boolean) => void;
  onIncludeKakaoChange: (value: boolean) => void;
  onResidentCategoryChange: (value: "1" | "2") => void;
  onAnalysisModeChange: (value: "fixture" | "live") => void;
  onRun: () => void;
}

export function AnalysisView({
  sidos,
  sigungu,
  dongs,
  sido,
  sigunguName,
  selectedKeywords,
  defaultKeywords,
  extendedKeywords,
  useExtended,
  useCache,
  forceRefresh,
  includeNaver,
  includeSemas,
  includeKakao,
  kakaoRestConfigured,
  naverConfigured,
  enableNaverSearch,
  dongSelectionMode,
  selectedDongNames,
  residentCategory,
  analysisMode,
  enableDevTools,
  busy,
  onSidoChange,
  onSigunguChange,
  onDongSelectionModeChange,
  onSelectedDongNamesChange,
  onKeywordToggle,
  onSelectAllKeywords,
  onResetKeywords,
  onUseExtendedChange,
  onUseCacheChange,
  onForceRefreshChange,
  onIncludeNaverChange,
  onIncludeSemasChange,
  onIncludeKakaoChange,
  onResidentCategoryChange,
  onAnalysisModeChange,
  onRun
}: AnalysisViewProps) {
  const [dongQuery, setDongQuery] = useState("");
  const dongNames = useMemo(() => dongs.map((item) => item.dong).filter(Boolean) as string[], [dongs]);
  const filteredDongNames = useMemo(
    () => dongNames.filter((dong) => dong.includes(dongQuery.trim())),
    [dongNames, dongQuery]
  );
  const selectedSet = new Set(selectedDongNames);
  const selectedSummary = summarizeDongs(dongSelectionMode, dongNames, selectedDongNames);
  const wideSearch = (dongSelectionMode === "all" ? dongNames.length : selectedDongNames.length) * selectedKeywords.length > 20;
  const canRun =
    !busy
    && selectedKeywords.length > 0
    && Boolean(sido)
    && Boolean(sigunguName)
    && (dongSelectionMode === "all" || selectedDongNames.length > 0);

  const toggleDong = (dong: string) => {
    onSelectedDongNamesChange(selectedSet.has(dong)
      ? selectedDongNames.filter((item) => item !== dong)
      : [...selectedDongNames, dong]);
  };

  return (
    <section className="analysis-view" aria-labelledby="analysis-title">
      <div className="section-heading">
        <span className="eyebrow">분석</span>
        <h1 id="analysis-title">어느 지역의 영업 기회를 볼까요?</h1>
        <p>지역과 찾고 싶은 업체만 고르면 인구와 주변 업체를 함께 비교해요.</p>
      </div>

      <div className="analysis-form">
        <div className="form-grid">
          <SelectField id="sido" label="어느 시도를 볼까요?" value={sido} disabled={busy} onChange={(event) => onSidoChange(event.target.value)}>
            {sidos.map((item) => (
              <option key={item.sido} value={item.sido}>
                {item.sido}
              </option>
            ))}
          </SelectField>
          <SelectField
            id="sigungu"
            label="어느 시·군·구를 볼까요?"
            value={sigunguName}
            disabled={busy}
            onChange={(event) => onSigunguChange(event.target.value)}
          >
            {sigungu.map((item) => (
              <option key={item.sigungu || ""} value={item.sigungu || ""}>
                {item.sigungu}
              </option>
            ))}
          </SelectField>
        </div>

        <section className="dong-picker" aria-labelledby="dong-picker-title">
          <div className="section-subhead">
            <div>
              <h2 id="dong-picker-title">어느 읍면동을 분석할까요?</h2>
              <p>{selectedSummary}</p>
            </div>
          </div>
          <div className="segmented-control" role="group" aria-label="읍면동 선택 방식">
            <button
              type="button"
              className={dongSelectionMode === "all" ? "selected" : ""}
              disabled={busy}
              onClick={() => onDongSelectionModeChange("all")}
            >
              전체 읍면동
            </button>
            <button
              type="button"
              className={dongSelectionMode === "selected" ? "selected" : ""}
              disabled={busy}
              onClick={() => onDongSelectionModeChange("selected")}
            >
              특정 읍면동 선택
            </button>
          </div>
          {dongSelectionMode === "selected" && (
            <div className="dong-select-panel">
              <label className="search-field">
                <span className="sr-only">읍면동 검색</span>
                <input
                  value={dongQuery}
                  placeholder="읍면동 검색"
                  disabled={busy}
                  onChange={(event) => setDongQuery(event.target.value)}
                />
              </label>
              <div className="inline-actions">
                <Button variant="ghost" size="small" disabled={busy} onClick={() => onSelectedDongNamesChange(dongNames)}>
                  전체 선택
                </Button>
                <Button variant="ghost" size="small" disabled={busy} onClick={() => onSelectedDongNamesChange([])} icon={<RotateCcw aria-hidden="true" />}>
                  선택 초기화
                </Button>
                <span className="selection-count">{selectedDongNames.length}곳 선택</span>
              </div>
              <div className="dong-list">
                {filteredDongNames.map((dong) => (
                  <label key={dong} className="dong-checkbox">
                    <input
                      type="checkbox"
                      checked={selectedSet.has(dong)}
                      disabled={busy}
                      onChange={() => toggleDong(dong)}
                    />
                    {dong}
                  </label>
                ))}
              </div>
            </div>
          )}
          {busy && <p className="helper-copy">분석 중에는 지역 선택을 바꿀 수 없어요.</p>}
          {wideSearch && <p className="helper-copy">선택한 지역이 많아 검색에 시간이 조금 더 걸릴 수 있어요.</p>}
        </section>

        <section className="keyword-section" aria-labelledby="keyword-title">
          <div className="section-subhead">
            <h2 id="keyword-title">어떤 업체를 찾을까요?</h2>
            <div className="inline-actions">
              <Button variant="ghost" size="small" onClick={onSelectAllKeywords}>전체 선택</Button>
              <Button variant="ghost" size="small" onClick={onResetKeywords} icon={<RotateCcw aria-hidden="true" />}>
                선택 초기화
              </Button>
            </div>
          </div>
          <div className="keyword-chips">
            {[...defaultKeywords, ...(useExtended ? extendedKeywords : [])].map((keyword) => {
              const selected = selectedKeywords.includes(keyword);
              return (
                <button
                  key={keyword}
                  type="button"
                  className={`keyword-chip ${selected ? "selected" : ""}`}
                  aria-pressed={selected}
                  onClick={() => onKeywordToggle(keyword)}
                >
                  {keyword}
                </button>
              );
            })}
          </div>
        </section>

        {enableDevTools && (
          <details className="advanced-details" open>
            <summary>
              <ChevronDown aria-hidden="true" />
              개발 설정
            </summary>
            <div className="advanced-grid">
              <label className="toggle-row">
                <input type="checkbox" checked={useExtended} onChange={(event) => onUseExtendedChange(event.target.checked)} />
                확장 검색어 함께 보기
              </label>
              <label className="toggle-row">
                <input type="checkbox" checked={useCache} onChange={(event) => onUseCacheChange(event.target.checked)} />
                저장된 최신 데이터 사용
              </label>
              <label className="toggle-row">
                <input type="checkbox" checked={forceRefresh} onChange={(event) => onForceRefreshChange(event.target.checked)} />
                데이터 새로 수집
              </label>
              {enableNaverSearch && (
                <label className="toggle-row">
                  <input type="checkbox" checked={includeNaver} onChange={(event) => onIncludeNaverChange(event.target.checked)} />
                  네이버 비교 검색
                </label>
              )}
              <label className="toggle-row">
                <input type="checkbox" checked={includeSemas} onChange={(event) => onIncludeSemasChange(event.target.checked)} />
                상가정보 전체 조회
              </label>
              <label className="toggle-row">
                <input type="checkbox" checked={includeKakao} onChange={(event) => onIncludeKakaoChange(event.target.checked)} />
                카카오 장소 보완
              </label>
              {!kakaoRestConfigured && <p className="helper-copy">Kakao REST 키를 연결하면 장소 검색 결과도 확인할 수 있어요.</p>}
              {enableNaverSearch && !naverConfigured && <p className="helper-copy">Naver 키를 연결하면 개발 비교 검색을 실행할 수 있어요.</p>}
              <SelectField
                id="resident-category"
                label="주민등록 구분"
                value={residentCategory}
                onChange={(event) => onResidentCategoryChange(event.target.value as "1" | "2")}
              >
                <option value="1">전체 주민등록 인구</option>
                <option value="2">거주자만</option>
              </SelectField>
              <SelectField
                id="analysis-mode"
                label="개발용 데이터 모드"
                value={analysisMode}
                onChange={(event) => onAnalysisModeChange(event.target.value as "fixture" | "live")}
              >
                <option value="live">실제 연결</option>
                <option value="fixture">개발용 샘플</option>
              </SelectField>
            </div>
          </details>
        )}

        <div className="primary-action-row">
          <Button
            variant="primary"
            onClick={onRun}
            disabled={!canRun}
            icon={<Play aria-hidden="true" />}
          >
            이 지역 분석하기
          </Button>
        </div>
      </div>
    </section>
  );
}

function summarizeDongs(mode: "all" | "selected", allDongs: string[], selected: string[]) {
  if (allDongs.length === 0) return "시·군·구를 선택하면 하위 읍면동을 확인해요";
  if (mode === "all") return `하위 읍면동 ${allDongs.length}곳 전체를 분석해요`;
  if (selected.length === 0) return "분석할 읍면동을 선택해 주세요";
  if (selected.length === 1) return `${selected[0]}을 분석해요`;
  return `${selected[0]} 외 ${selected.length - 1}곳을 분석해요`;
}
