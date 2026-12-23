import { Copy, Download, ExternalLink, FolderOpen, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Button } from "../../components/Button";
import {
  hasDesktopBridge,
  openLastExportDirectory,
  openLastExportFile,
  saveExport,
  shouldWaitForDesktopBridge,
  type DesktopExportKind,
  type DesktopSaveResult
} from "../../desktopBridge";
import { EmptyState } from "../../components/EmptyState";
import { SelectField } from "../../components/SelectField";
import { StatusBadge } from "../../components/StatusBadge";
import { emptyBusinessFilters, filterBusinesses, type BusinessFilters } from "../../filters";
import { KakaoMap } from "../../KakaoMap";
import type { AnalysisResult, BusinessRecord, MapBounds } from "../../types";
import { statusLabel } from "../settings/readiness";
import { buildTargetRows, sortTargetRows, type TargetSort } from "./targeting";

interface ResultsViewProps {
  result: AnalysisResult | null;
  selectedBusinessId: string | null;
  onSelectBusiness: (id: string | null) => void;
  sampleMode?: boolean;
  onToast: (message: string) => void;
  onSearchMapArea?: (bounds: MapBounds) => void;
  mapSearchBusy?: boolean;
  enableDevTools?: boolean;
}

const sortLabels: Record<TargetSort, string> = {
  senior_desc: "65세 이상 인구가 많은 순",
  working_desc: "20~64세 인구가 많은 순",
  business_asc: "관련 업체가 적은 순"
};

export function ResultsView({
  result,
  selectedBusinessId,
  onSelectBusiness,
  sampleMode,
  onToast,
  onSearchMapArea,
  mapSearchBusy,
  enableDevTools
}: ResultsViewProps) {
  const [filters, setFilters] = useState<BusinessFilters>(emptyBusinessFilters);
  const [sort, setSort] = useState<TargetSort>("senior_desc");
  const [showGender, setShowGender] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const [exportBusy, setExportBusy] = useState<DesktopExportKind | null>(null);
  const [lastExport, setLastExport] = useState<DesktopSaveResult | null>(null);
  const [bridgeReady, setBridgeReady] = useState(hasDesktopBridge);

  const filteredBusinesses = useMemo(
    () => sortBusinessesForDisplay(filterBusinesses(result?.businesses || [], filters)),
    [result?.businesses, filters]
  );
  const selectedBusiness = filteredBusinesses.find((business) => business.id === selectedBusinessId)
    || result?.businesses.find((business) => business.id === selectedBusinessId)
    || null;
  const dongOptions = useMemo(
    () =>
      Array.from(
        new Set((result?.businesses || []).map((item) => item.admin_dong_name).filter((dong): dong is string => Boolean(dong)))
      ).sort(),
    [result]
  );
  const sources = useMemo(() => Array.from(new Set((result?.businesses || []).flatMap((item) => item.sources))).sort(), [result]);
  const keywords = useMemo(
    () => Array.from(new Set((result?.businesses || []).map((item) => item.matched_keyword || item.searched_keyword).filter(Boolean) as string[])).sort(),
    [result]
  );
  const targetRows = useMemo(() => sortTargetRows(buildTargetRows(result), sort), [result, sort]);
  const sourceSummary = useMemo(() => buildSourceSummary(result?.businesses || []), [result?.businesses]);
  const businessRegionSummary = `${filters.dong || "전체 읍면동"} 업체 ${filteredBusinesses.length}곳`;

  useEffect(() => {
    const markBridgeReady = () => setBridgeReady(hasDesktopBridge());
    markBridgeReady();
    window.addEventListener("pywebviewready", markBridgeReady);
    return () => window.removeEventListener("pywebviewready", markBridgeReady);
  }, []);

  const handleSaveExport = async (kind: DesktopExportKind) => {
    if (!result || exportBusy) return;
    const usesNativeSave = bridgeReady || shouldWaitForDesktopBridge();
    if (usesNativeSave) {
      onToast("저장 위치를 선택해 주세요");
    }
    setExportBusy(kind);
    try {
      const outcome = await saveExport(result, kind);
      if (outcome.result.status === "cancelled") {
        onToast("저장을 취소했어요");
        return;
      }
      if (outcome.result.status === "error") {
        onToast(exportErrorMessage(kind, outcome.result.message));
        return;
      }
      onToast(exportSuccessMessage(kind));
      setLastExport(outcome.native ? outcome.result : null);
      setBridgeReady(outcome.native || hasDesktopBridge());
    } catch {
      onToast(exportErrorMessage(kind));
    } finally {
      setExportBusy(null);
    }
  };

  const handleOpenLastExport = async (target: "file" | "directory") => {
    const response = target === "file" ? await openLastExportFile() : await openLastExportDirectory();
    if (response.status === "opened") {
      onToast(target === "file" ? "파일을 열었어요" : "저장 폴더를 열었어요");
      return;
    }
    onToast(response.message || "파일을 열지 못했어요.");
  };

  if (!result) {
    return (
      <section className="results-empty" aria-label="분석 결과">
        <EmptyState title="아직 분석 결과가 없어요." description="지역과 키워드를 고른 뒤 분석을 시작해 주세요." />
      </section>
    );
  }

  return (
    <section className="results-view" aria-labelledby="results-title">
      {sampleMode && <div className="sample-banner">샘플 화면이에요. 실제 분석 결과가 아니에요.</div>}
      <div className="section-heading">
        <span className="eyebrow">결과</span>
        <h1 id="results-title">어느 지역을 먼저 공략하면 좋을까요?</h1>
        <p>{result.request.sido} {result.request.sigungu}의 인구와 업체 분포를 비교했어요.</p>
      </div>

      <div className="metric-grid" aria-label="핵심 요약">
        <Metric label="전체 인구" value={formatNumber(result.summary.total_population)} />
        <Metric label="20~64세" value={formatNumber(result.summary.total_20_64)} />
        <Metric label="65세 이상" value={formatNumber(result.summary.total_65_plus)} />
        <Metric label="관련 업체" value={formatNumber(result.summary.business_count)} />
      </div>

      <section className="target-section" aria-labelledby="target-title">
        <div className="section-subhead">
          <div>
            <h2 id="target-title">읍면동 타깃 우선순위</h2>
            <p>영업 판단에 필요한 핵심 값만 먼저 보여드려요.</p>
          </div>
          <div className="target-controls">
            <SelectField id="target-sort" label="정렬 기준" value={sort} onChange={(event) => setSort(event.target.value as TargetSort)}>
              {Object.entries(sortLabels).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </SelectField>
            <Button variant="ghost" onClick={() => setShowGender((value) => !value)}>
              남성/여성 상세 보기
            </Button>
          </div>
        </div>
        <div className="target-table-wrap">
          <table className="target-table">
            <thead>
              <tr>
                <th>순위</th>
                <th>읍면동</th>
                <th>20~64세</th>
                <th>65세 이상</th>
                <th>관련 업체</th>
                {showGender && <th>남성/여성 상세</th>}
              </tr>
            </thead>
            <tbody>
              {targetRows.map((item, index) => (
                <tr key={item.row.admin_code || item.row.dong}>
                  <td>{index + 1}</td>
                  <td><strong>{item.row.dong}</strong></td>
                  <td>{formatNumber(item.working)}</td>
                  <td>{formatNumber(item.seniors)}</td>
                  <td>{formatNumber(item.businessCount)}</td>
                  {showGender && (
                    <td>
                      20~64세 남 {formatNumber(item.row.male_20_64)} / 여 {formatNumber(item.row.female_20_64)}
                      <br />
                      65세 이상 남 {formatNumber(item.row.male_65_plus)} / 여 {formatNumber(item.row.female_65_plus)}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="map-business-layout" aria-label="지도와 업체 목록">
        <KakaoMap
          businesses={filteredBusinesses}
          selectedId={selectedBusinessId}
          onSelect={onSelectBusiness}
          onSearchBounds={onSearchMapArea}
          searchBusy={mapSearchBusy}
        />
        <section className="business-panel" aria-labelledby="business-title">
          <div className="section-subhead">
            <div>
              <h2 id="business-title">업체 목록</h2>
              <p>업체 {result.businesses.length}곳을 찾았어요.</p>
            </div>
            <Button
              size="icon"
              variant="ghost"
              aria-label="업체 필터 초기화"
              icon={<SlidersHorizontal aria-hidden="true" />}
              onClick={() => setFilters(emptyBusinessFilters)}
            />
          </div>
          <div className="source-summary" aria-label="업체 출처 요약">
            <span>상가정보 {sourceSummary.semas}</span>
            <span>카카오 추가 {sourceSummary.kakaoOnly}</span>
            {sourceSummary.naverOnly > 0 && <span>네이버 추가 {sourceSummary.naverOnly}</span>}
            {enableDevTools && <span>중복 {sourceSummary.merged}곳 병합</span>}
          </div>
          <div className="business-filters">
            <label className="business-filter-field search-field">
              <span className="filter-label">업체 검색</span>
              <Search aria-hidden="true" />
              <input
                aria-label="업체 검색"
                value={filters.query}
                placeholder="업체명, 주소, 업종"
                onChange={(event) => setFilters((prev) => ({ ...prev, query: event.target.value }))}
              />
            </label>
            <label className="business-filter-field">
              <span className="filter-label">읍면동</span>
              <select aria-label="읍면동 필터" value={filters.dong} onChange={(event) => setFilters((prev) => ({ ...prev, dong: event.target.value }))}>
                <option value="">전체 읍면동</option>
                {dongOptions.map((dong) => <option key={dong} value={dong}>{dong}</option>)}
              </select>
            </label>
            <label className="business-filter-field">
              <span className="filter-label">출처</span>
              <select aria-label="출처 필터" value={filters.source} onChange={(event) => setFilters((prev) => ({ ...prev, source: event.target.value }))}>
                <option value="">전체 출처</option>
                {sources.map((source) => <option key={source} value={source}>{sourceLabel(source)}</option>)}
              </select>
            </label>
            <label className="business-filter-field">
              <span className="filter-label">키워드</span>
              <select aria-label="키워드 필터" value={filters.keyword} onChange={(event) => setFilters((prev) => ({ ...prev, keyword: event.target.value }))}>
                <option value="">전체 키워드</option>
                {keywords.map((keyword) => <option key={keyword} value={keyword}>{keyword}</option>)}
              </select>
            </label>
          </div>
          <p className="business-filter-summary" aria-live="polite">{businessRegionSummary}</p>
          <BusinessList
            businesses={filteredBusinesses}
            selectedId={selectedBusinessId}
            onSelect={(business) => onSelectBusiness(business.id)}
          />
          <BusinessDetail business={selectedBusiness} onToast={onToast} enableDevTools={enableDevTools} />
          <div className="export-actions">
            <Button
              size="small"
              icon={<Download aria-hidden="true" />}
              onClick={() => handleSaveExport("excel")}
              disabled={exportBusy !== null}
            >
              {exportBusy === "excel" ? "저장 중" : "Excel로 저장"}
            </Button>
            <Button
              size="small"
              icon={<Download aria-hidden="true" />}
              onClick={() => handleSaveExport("geojson")}
              disabled={exportBusy !== null}
            >
              {exportBusy === "geojson" ? "저장 중" : "GeoJSON으로 저장"}
            </Button>
            <Button
              size="small"
              icon={<Download aria-hidden="true" />}
              onClick={() => handleSaveExport("csvZip")}
              disabled={exportBusy !== null}
            >
              {exportBusy === "csvZip" ? "저장 중" : "CSV 묶음으로 저장"}
            </Button>
            {lastExport?.status === "saved" && (
              <>
                <Button
                  size="small"
                  variant="ghost"
                  icon={<ExternalLink aria-hidden="true" />}
                  onClick={() => handleOpenLastExport("file")}
                >
                  파일 열기
                </Button>
                <Button
                  size="small"
                  variant="ghost"
                  icon={<FolderOpen aria-hidden="true" />}
                  onClick={() => handleOpenLastExport("directory")}
                >
                  저장 폴더 열기
                </Button>
              </>
            )}
          </div>
        </section>
      </section>

      <section className="data-status" aria-labelledby="data-status-title">
        <div className="section-subhead">
          <div>
            <h2 id="data-status-title">데이터 상태</h2>
            <p>필요한 데이터가 어느 정도 준비됐는지 확인해요.</p>
          </div>
          {enableDevTools && (
            <Button variant="ghost" onClick={() => setShowDetails((value) => !value)}>
              상세 보기
            </Button>
          )}
        </div>
        <div className="data-status-grid">
          {result.steps.map((step) => (
            <div key={`${step.source}-${step.name}`} className="data-status-item">
              <span>{step.name}</span>
              <StatusBadge tone={isReadyStatus(step.status) ? "ready" : "attention"}>
                {statusLabel(step.status)}
              </StatusBadge>
              <small>{step.collected_count}/{step.requested_count || step.collected_count}건</small>
            </div>
          ))}
        </div>
        {enableDevTools && showDetails && (
          <div className="technical-details">
            {result.steps.map((step) => (
              <pre key={`${step.source}-${step.name}-details`}>
                {JSON.stringify(
                  {
                    source: step.source,
                    requested_count: step.requested_count,
                    collected_count: step.collected_count,
                    saved_count: step.saved_count,
                    page_count: step.page_count,
                    error_code: step.error_code,
                    status: step.status
                  },
                  null,
                  2
                )}
              </pre>
            ))}
          </div>
        )}
      </section>
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <article className="metric-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}

function BusinessList({
  businesses,
  selectedId,
  onSelect
}: {
  businesses: BusinessRecord[];
  selectedId: string | null;
  onSelect: (business: BusinessRecord) => void;
}) {
  if (businesses.length === 0) {
    return <EmptyState title="조건에 맞는 업체를 찾지 못했어요." description="필터를 조금 넓혀 보세요." />;
  }
  return (
    <div className="business-list" role="list">
      {businesses.map((business) => (
        <button
          key={business.id}
          type="button"
          className={`business-row ${business.id === selectedId ? "selected" : ""}`}
          onClick={() => onSelect(business)}
        >
          <strong>{business.name}</strong>
          <span>{business.admin_dong_name || "행정동 미확정"} · {business.matched_keyword || business.searched_keyword || "키워드 없음"}</span>
          <small>
            {hasPhone(business.phone) ? "전화번호 있음" : "전화번호 없음"} · {business.sources.map(sourceLabel).join(", ")}
          </small>
        </button>
      ))}
    </div>
  );
}

function BusinessDetail({
  business,
  onToast,
  enableDevTools
}: {
  business: BusinessRecord | null;
  onToast: (message: string) => void;
  enableDevTools?: boolean;
}) {
  if (!business) {
    return <EmptyState title="업체를 선택해 주세요." description="목록이나 지도 마커를 선택하면 상세 정보를 보여드려요." />;
  }
  const copy = async (value: string | null | undefined, message: string) => {
    if (!value) return;
    await navigator.clipboard?.writeText?.(value);
    onToast(message);
  };
  return (
    <aside className="business-detail" aria-label="업체 상세">
      <h3>{business.name}</h3>
      <dl>
        <div><dt>읍면동</dt><dd>{business.admin_dong_name || "행정동 미확정"}</dd></div>
        <div><dt>주소</dt><dd>{business.road_address || business.lot_address || "-"}</dd></div>
        <div><dt>업종</dt><dd>{business.category_small || business.category_medium || "-"}</dd></div>
        <div><dt>전화번호</dt><dd>{hasPhone(business.phone) ? business.phone : "전화번호 없음"}</dd></div>
        <div><dt>출처</dt><dd>{sourceSentence(business.sources)}</dd></div>
        {enableDevTools && (
          <>
            <div><dt>병합 신뢰도</dt><dd>{business.merge_confidence || "단일 출처"}</dd></div>
            <div><dt>병합 근거</dt><dd>{business.merge_reason || "단일 출처"}</dd></div>
            <div><dt>덮어쓴 필드</dt><dd>{business.overwritten_fields?.join(", ") || "-"}</dd></div>
            <div><dt>필드별 출처</dt><dd>{business.field_sources ? JSON.stringify(business.field_sources) : "-"}</dd></div>
          </>
        )}
      </dl>
      <div className="inline-actions">
        <Button variant="ghost" size="small" icon={<Copy aria-hidden="true" />} onClick={() => copy(business.phone, "전화번호를 복사했어요")} disabled={!hasPhone(business.phone)}>
          전화번호 복사
        </Button>
        <Button variant="ghost" size="small" icon={<Copy aria-hidden="true" />} onClick={() => copy(business.road_address || business.lot_address, "주소를 복사했어요.")}>
          주소 복사
        </Button>
        {business.homepage_url && <BusinessLink href={business.homepage_url} label="홈페이지" />}
        {business.kakao_place_url && <BusinessLink href={business.kakao_place_url} label="카카오맵" />}
        {business.naver_link_url && <BusinessLink href={business.naver_link_url} label="네이버" />}
      </div>
    </aside>
  );
}

function BusinessLink({ href, label }: { href: string; label: string }) {
  return (
    <a className="button button-ghost button-small" href={href} target="_blank" rel="noreferrer">
      <ExternalLink aria-hidden="true" /> {label}
    </a>
  );
}

function formatNumber(value?: number | null) {
  if (value == null) return "-";
  return new Intl.NumberFormat("ko-KR").format(value);
}

export function hasPhone(value?: string | null) {
  return Boolean(value?.trim());
}

export function sortBusinessesForDisplay(businesses: BusinessRecord[]) {
  return [...businesses].sort((a, b) => {
    const phoneDifference = Number(hasPhone(b.phone)) - Number(hasPhone(a.phone));
    if (phoneDifference !== 0) return phoneDifference;
    return a.name.localeCompare(b.name, "ko-KR");
  });
}

function sourceLabel(source: string) {
  const labels: Record<string, string> = {
    SEMAS: "상가정보",
    KAKAO: "카카오",
    NAVER: "네이버",
    MANUAL: "수동"
  };
  return labels[source] || source;
}

function sourceSentence(sources: string[]) {
  const labels = sources.map(sourceLabel);
  if (labels.length === 0) return "출처 확인 전";
  return `${labels.join("·")}에서 확인했어요`;
}

function isReadyStatus(status: string) {
  return ["complete", "complete_within_exposed_results", "limited", "cached", "fixture"].includes(status);
}

function buildSourceSummary(businesses: BusinessRecord[]) {
  return {
    semas: businesses.filter((business) => business.sources.includes("SEMAS")).length,
    kakaoOnly: businesses.filter((business) => business.sources.includes("KAKAO") && !business.sources.includes("SEMAS")).length,
    naverOnly: businesses.filter((business) => business.sources.includes("NAVER") && !business.sources.includes("SEMAS") && !business.sources.includes("KAKAO")).length,
    merged: businesses.filter((business) => new Set(business.sources).size > 1).length
  };
}

function exportSuccessMessage(kind: DesktopExportKind) {
  if (kind === "excel") return "Excel 파일을 저장했어요";
  if (kind === "geojson") return "GeoJSON 파일을 저장했어요";
  return "CSV 묶음을 저장했어요";
}

function exportErrorMessage(kind: DesktopExportKind, message?: string) {
  const firstLine = kind === "excel" ? "Excel 파일을 저장하지 못했어요." : message || "파일을 저장하지 못했어요.";
  return `${firstLine}\n저장 위치와 파일 권한을 확인해 주세요.`;
}
