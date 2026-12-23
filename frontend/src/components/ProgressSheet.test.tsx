import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
// @ts-ignore -- Node types can be present transitively through Playwright depending on the installer.
import { readFileSync } from "node:fs";
import { ProgressSheet, formatElapsedTime, getLongLoadingNotice, getTimedGuidance } from "./ProgressSheet";

const startedAt = new Date("2026-06-14T00:00:00Z").getTime();

describe("ProgressSheet", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("formats elapsed time without fake completion estimates", () => {
    expect(formatElapsedTime(12)).toBe("12초");
    expect(formatElapsedTime(68)).toBe("1분 8초");
    expect(getTimedGuidance(0)).toBe("인구 데이터를 불러오고 있어요.");
    expect(getTimedGuidance(10)).toBe("선택한 지역의 업체를 확인하고 있어요.");
    expect(getTimedGuidance(25)).toBe("여러 출처의 중복 업체를 정리하고 있어요.");
    expect(getTimedGuidance(45)).toBe("주소와 행정동 정보를 연결하고 있어요.");
    expect(getTimedGuidance(60)).toBe("선택한 지역이나 키워드가 많으면 조금 더 걸릴 수 있어요.");
    expect(getLongLoadingNotice(30)).toBe("지역과 키워드가 많을수록 시간이 더 걸릴 수 있어요.");
    expect(getLongLoadingNotice(60)).toBe("분석은 계속 진행 중이에요. 창을 닫지 말아 주세요.");
    expect(getLongLoadingNotice(120)).toBe("데이터 제공 기관의 응답이 평소보다 늦어요.\n조금만 더 기다려 주세요.");
  });

  it("shows an accessible indeterminate analysis panel without percentages", () => {
    vi.useFakeTimers();
    vi.setSystemTime(startedAt);

    render(<ProgressSheet open kind="analysis" startedAt={startedAt} />);

    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText("지역 데이터를 분석하고 있어요")).toBeInTheDocument();
    expect(screen.getByText("인구와 관련 업체를 함께 확인하고 있어요.")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "분석 진행 중" })).toHaveAttribute(
      "aria-valuetext",
      "데이터를 불러오고 있어요"
    );
    expect(screen.getByText("0초 동안 확인하고 있어요")).toBeInTheDocument();
    expect(status).not.toHaveTextContent(/%|80% 완료|곧 완료|남은 시간|상가정보 완료/);
  });

  it("updates elapsed time every second and shows long-running guidance", () => {
    vi.useFakeTimers();
    vi.setSystemTime(startedAt);

    render(<ProgressSheet open kind="analysis" startedAt={startedAt} />);

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(screen.getByText("1초 동안 확인하고 있어요")).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(59_000);
    });
    expect(screen.getByText("1분 0초 동안 확인하고 있어요")).toBeInTheDocument();
    expect(screen.getByText("분석은 계속 진행 중이에요. 창을 닫지 말아 주세요.")).toBeInTheDocument();
  });

  it("uses dedicated copy for map search and settings checks", () => {
    const { rerender } = render(<ProgressSheet open kind="map_search" startedAt={startedAt} />);

    expect(screen.getByText("현재 지도 영역을 검색하고 있어요")).toBeInTheDocument();
    expect(screen.getByText("새로운 업체를 확인하고 기존 결과와 합치고 있어요.")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "지도 영역 검색 진행 중" })).toBeInTheDocument();

    rerender(<ProgressSheet open kind="settings" startedAt={startedAt} />);

    expect(screen.getByText("연결 상태를 확인하고 있어요")).toBeInTheDocument();
    expect(screen.getByText("입력한 키가 정상적으로 동작하는지 확인하고 있어요.")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "연결 상태 확인 진행 중" })).toBeInTheDocument();
  });

  it("shows explicit cancel actions for analysis and map search only", () => {
    const onCancel = vi.fn();
    const { rerender } = render(<ProgressSheet open kind="analysis" startedAt={startedAt} onCancel={onCancel} />);

    fireEvent.click(screen.getByRole("button", { name: "분석 취소" }));
    expect(onCancel).toHaveBeenCalledTimes(1);

    rerender(<ProgressSheet open kind="map_search" startedAt={startedAt} onCancel={onCancel} cancelling />);
    expect(screen.getByRole("button", { name: "취소하고 있어요" })).toBeDisabled();

    rerender(<ProgressSheet open kind="settings" startedAt={startedAt} onCancel={onCancel} />);
    expect(screen.queryByRole("button", { name: /취소/ })).not.toBeInTheDocument();
  });

  it("does not close from Escape or dim background clicks", () => {
    render(<ProgressSheet open kind="analysis" startedAt={startedAt} />);

    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(screen.getByRole("status"));

    expect(screen.getByText("지역 데이터를 분석하고 있어요")).toBeInTheDocument();
  });

  it("keeps reduced-motion progress styling available", () => {
    const css = readFileSync("src/style.css", "utf8");

    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
    expect(css).toContain(".progress-bar-indicator");
    expect(css).toContain("progress-pulse");
    expect(css).toContain("animation: progress-pulse 1.5s ease-in-out infinite");
  });
});
