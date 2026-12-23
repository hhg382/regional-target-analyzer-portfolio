import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AnalysisView } from "./AnalysisView";

describe("AnalysisView Naver policy", () => {
  it("hides the Naver toggle unless the development Naver flag is enabled", () => {
    const { rerender } = render(<AnalysisView {...props()} enableDevTools enableNaverSearch={false} />);

    expect(screen.queryByText("네이버 비교 검색")).not.toBeInTheDocument();

    rerender(<AnalysisView {...props()} enableDevTools enableNaverSearch />);

    expect(screen.getByText("네이버 비교 검색")).toBeInTheDocument();
  });
});

function props(): Parameters<typeof AnalysisView>[0] {
  return {
    sidos: [{ sido: "경상북도" }],
    sigungu: [{ sido: "경상북도", sigungu: "경산시" }],
    dongs: [{ sido: "경상북도", sigungu: "경산시", dong: "하양읍" }],
    sido: "경상북도",
    sigunguName: "경산시",
    selectedKeywords: ["오토바이"],
    defaultKeywords: ["오토바이"],
    extendedKeywords: [],
    useExtended: true,
    useCache: true,
    forceRefresh: false,
    includeNaver: false,
    includeSemas: true,
    includeKakao: true,
    kakaoRestConfigured: true,
    naverConfigured: false,
    enableNaverSearch: false,
    dongSelectionMode: "all",
    selectedDongNames: [],
    residentCategory: "1",
    analysisMode: "live",
    enableDevTools: false,
    busy: false,
    onSidoChange: vi.fn(),
    onSigunguChange: vi.fn(),
    onDongSelectionModeChange: vi.fn(),
    onSelectedDongNamesChange: vi.fn(),
    onKeywordToggle: vi.fn(),
    onSelectAllKeywords: vi.fn(),
    onResetKeywords: vi.fn(),
    onUseExtendedChange: vi.fn(),
    onUseCacheChange: vi.fn(),
    onForceRefreshChange: vi.fn(),
    onIncludeNaverChange: vi.fn(),
    onIncludeSemasChange: vi.fn(),
    onIncludeKakaoChange: vi.fn(),
    onResidentCategoryChange: vi.fn(),
    onAnalysisModeChange: vi.fn(),
    onRun: vi.fn()
  };
}
