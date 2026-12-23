import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AnalysisResult, BusinessRecord } from "../../types";
import { ResultsView, sortBusinessesForDisplay } from "./ResultsView";

afterEach(() => {
  delete window.pywebview;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("business display ordering", () => {
  it("prioritizes businesses with valid phone numbers without mutating the original list", () => {
    const businesses = [
      business("empty", "가가상점", null),
      business("blank", "나나상점", "   "),
      business("phone-b", "하나상점", "000-111-1111"),
      business("phone-a", "가나상점", "000-222-2222")
    ];

    const sorted = sortBusinessesForDisplay(businesses);

    expect(sorted.map((item) => item.id)).toEqual(["phone-a", "phone-b", "empty", "blank"]);
    expect(businesses.map((item) => item.id)).toEqual(["empty", "blank", "phone-b", "phone-a"]);
  });

  it("keeps phone-first ordering after filters are applied", () => {
    render(
      <ResultsView
        result={result([
          business("no-phone", "하양 무전화", null, "하양읍"),
          business("with-phone", "하양 전화", "000-000-0000", "하양읍"),
          business("other", "서부 전화", "000-111-1111", "서부2동")
        ])}
        selectedBusinessId="no-phone"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
      />
    );

    fireEvent.change(screen.getByLabelText("읍면동 필터"), { target: { value: "하양읍" } });
    const rows = within(screen.getByRole("list")).getAllByRole("button");

    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining("하양 전화"),
      expect.stringContaining("하양 무전화")
    ]);
    expect(screen.getByRole("heading", { name: "하양 무전화" })).toBeInTheDocument();
  });

  it("keeps full administrative district labels through filter changes", () => {
    render(
      <ResultsView
        result={result([
          business("hayang", "하양 전화", "000-000-0000", "하양읍", "SEMAS", "오토바이"),
          business("jinryang", "진량 전화", "000-111-1111", "진량읍", "NAVER", "전기스쿠터"),
          business("apryang", "압량 전화", "000-222-2222", "압량읍", "KAKAO", "오토바이"),
          business("dongbu", "동부 전화", "000-333-3333", "동부동", "SEMAS", "전기스쿠터"),
          business("suseong", "수성 전화", "000-444-4444", "수성4가동", "NAVER", "배터리 교체"),
          business("sangin", "상인 전화", "000-555-5555", "상인2동", "KAKAO", "오토바이"),
          business("jeonggwan", "정관 전화", "000-666-6666", "정관읍", "SEMAS", "배터리 교체")
        ])}
        selectedBusinessId="hayang"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
      />
    );

    const dongSelect = screen.getByLabelText("읍면동 필터") as HTMLSelectElement;
    const sourceSelect = screen.getByLabelText("출처 필터") as HTMLSelectElement;
    const keywordSelect = screen.getByLabelText("키워드 필터") as HTMLSelectElement;

    expect(Array.from(dongSelect.options).map((option) => option.textContent)).toEqual([
      "전체 읍면동",
      "동부동",
      "상인2동",
      "수성4가동",
      "압량읍",
      "정관읍",
      "진량읍",
      "하양읍"
    ]);
    expect(Array.from(dongSelect.options).map((option) => option.value)).toEqual([
      "",
      "동부동",
      "상인2동",
      "수성4가동",
      "압량읍",
      "정관읍",
      "진량읍",
      "하양읍"
    ]);

    fireEvent.change(dongSelect, { target: { value: "하양읍" } });
    expect(dongSelect.value).toBe("하양읍");
    expect(screen.getByText("하양읍 업체 1곳")).toBeInTheDocument();

    fireEvent.change(sourceSelect, { target: { value: "SEMAS" } });
    expect(dongSelect.value).toBe("하양읍");

    fireEvent.change(keywordSelect, { target: { value: "오토바이" } });
    expect(dongSelect.value).toBe("하양읍");

    fireEvent.change(dongSelect, { target: { value: "수성4가동" } });
    expect(dongSelect.value).toBe("수성4가동");
    expect(screen.getByText("수성4가동 업체 0곳")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("업체 필터 초기화"));

    expect(dongSelect.value).toBe("");
    expect(sourceSelect.value).toBe("");
    expect(keywordSelect.value).toBe("");
    expect(screen.getByText("전체 읍면동 업체 7곳")).toBeInTheDocument();
  });
});

describe("desktop export actions", () => {
  it("uses the pywebview native save bridge and opens the last saved file without passing paths", async () => {
    const onToast = vi.fn();
    const saveExcel = vi.fn().mockResolvedValue({
      status: "saved",
      filename: "경상북도_경산시_영업타깃분석_5.xlsx",
      path: "C:\\Users\\tester\\Desktop\\경상북도_경산시_영업타깃분석_5.xlsx",
      directory: "C:\\Users\\tester\\Desktop"
    });
    const openFile = vi.fn().mockResolvedValue({ status: "opened" });
    const openDirectory = vi.fn().mockResolvedValue({ status: "opened" });
    window.pywebview = {
      api: {
        save_excel_as: saveExcel,
        open_last_export_file: openFile,
        open_last_export_directory: openDirectory
      }
    };

    render(
      <ResultsView
        result={result([business("with-phone", "하양 전화", "000-000-0000")], "5")}
        selectedBusinessId="with-phone"
        onSelectBusiness={vi.fn()}
        onToast={onToast}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Excel로 저장" }));

    await screen.findByRole("button", { name: "파일 열기" });
    expect(saveExcel).toHaveBeenCalledWith("5");
    expect(saveExcel).toHaveBeenCalledTimes(1);
    expect(onToast).toHaveBeenCalledWith("저장 위치를 선택해 주세요");
    expect(onToast).toHaveBeenCalledWith("Excel 파일을 저장했어요");

    fireEvent.click(screen.getByRole("button", { name: "파일 열기" }));
    fireEvent.click(screen.getByRole("button", { name: "저장 폴더 열기" }));

    expect(openFile).toHaveBeenCalledWith();
    expect(openDirectory).toHaveBeenCalledWith();
    expect(openFile).not.toHaveBeenCalledWith(expect.stringContaining("C:\\"));
    expect(openDirectory).not.toHaveBeenCalledWith(expect.stringContaining("C:\\"));
  });

  it("falls back to browser blob downloads when the pywebview bridge is absent", async () => {
    const onToast = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const createObjectURL = vi.fn().mockReturnValue("blob:download");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const fetch = vi.fn().mockResolvedValue(new Response("xlsx", { status: 200 }));
    vi.stubGlobal("fetch", fetch);

    render(
      <ResultsView
        result={result([business("with-phone", "하양 전화", "000-000-0000")], "5")}
        selectedBusinessId="with-phone"
        onSelectBusiness={vi.fn()}
        onToast={onToast}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Excel로 저장" }));

    await screen.findByText("Excel로 저장");
    expect(fetch).toHaveBeenCalledWith("/api/analysis/5/export/excel");
    expect(click).toHaveBeenCalled();
    expect(createObjectURL).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:download");
    expect(onToast).toHaveBeenCalledWith("Excel 파일을 저장했어요");
    expect(screen.queryByRole("button", { name: "파일 열기" })).not.toBeInTheDocument();
  });

  it("disables export buttons while saving", async () => {
    let resolveSave!: (value: { status: "cancelled" }) => void;
    const savePromise = new Promise<{ status: "cancelled" }>((resolve) => {
      resolveSave = resolve;
    });
    window.pywebview = {
      api: {
        save_excel_as: vi.fn().mockReturnValue(savePromise)
      }
    };

    render(
      <ResultsView
        result={result([business("with-phone", "하양 전화", "000-000-0000")], "5")}
        selectedBusinessId="with-phone"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Excel로 저장" }));

    expect(screen.getByRole("button", { name: "저장 중" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "GeoJSON으로 저장" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "CSV 묶음으로 저장" })).toBeDisabled();

    resolveSave({ status: "cancelled" });
    await screen.findByRole("button", { name: "Excel로 저장" });
  });

  it("shows cancellation and error feedback from the native bridge", async () => {
    const onToast = vi.fn();
    const saveExcel = vi
      .fn()
      .mockResolvedValueOnce({ status: "cancelled" })
      .mockResolvedValueOnce({ status: "error", message: "Excel 파일을 저장하지 못했어요." });
    window.pywebview = { api: { save_excel_as: saveExcel } };

    render(
      <ResultsView
        result={result([business("with-phone", "하양 전화", "000-000-0000")], "5")}
        selectedBusinessId="with-phone"
        onSelectBusiness={vi.fn()}
        onToast={onToast}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Excel로 저장" }));
    await screen.findByRole("button", { name: "Excel로 저장" });
    fireEvent.click(screen.getByRole("button", { name: "Excel로 저장" }));

    await screen.findByRole("button", { name: "Excel로 저장" });
    expect(onToast).toHaveBeenCalledWith("저장을 취소했어요");
    expect(onToast).toHaveBeenCalledWith(
      "Excel 파일을 저장하지 못했어요.\n저장 위치와 파일 권한을 확인해 주세요."
    );
  });

  it("routes GeoJSON and CSV ZIP saves through dedicated bridge methods", async () => {
    const saveGeoJson = vi.fn().mockResolvedValue({ status: "saved", filename: "map.geojson", path: "C:\\map.geojson", directory: "C:\\" });
    const saveCsvZip = vi.fn().mockResolvedValue({ status: "saved", filename: "csv.zip", path: "C:\\csv.zip", directory: "C:\\" });
    window.pywebview = {
      api: {
        save_geojson_as: saveGeoJson,
        save_csv_zip_as: saveCsvZip
      }
    };

    render(
      <ResultsView
        result={result([business("with-phone", "하양 전화", "000-000-0000")], "5")}
        selectedBusinessId="with-phone"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "GeoJSON으로 저장" }));
    await screen.findByRole("button", { name: "GeoJSON으로 저장" });
    fireEvent.click(screen.getByRole("button", { name: "CSV 묶음으로 저장" }));

    await screen.findByRole("button", { name: "CSV 묶음으로 저장" });
    expect(saveGeoJson).toHaveBeenCalledWith("5");
    expect(saveCsvZip).toHaveBeenCalledWith("5");
  });
});

describe("merge metadata visibility", () => {
  it("does not show an empty Naver source summary for SEMAS and Kakao results", () => {
    render(
      <ResultsView
        result={result([business("semas", "상가정보", "000-000-0000"), mergedBusiness()])}
        selectedBusinessId="semas"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
      />
    );

    expect(screen.getByText("상가정보 2")).toBeInTheDocument();
    expect(screen.getByText("카카오 추가 0")).toBeInTheDocument();
    expect(screen.queryByText(/네이버 추가/)).not.toBeInTheDocument();
    expect(Array.from((screen.getByLabelText("출처 필터") as HTMLSelectElement).options).map((option) => option.textContent)).toEqual([
      "전체 출처",
      "카카오",
      "상가정보"
    ]);
  });

  it("hides internal merge details in the normal results UI while keeping source context", () => {
    render(
      <ResultsView
        result={result([mergedBusiness()])}
        selectedBusinessId="merged"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
      />
    );

    expect(screen.getByText("상가정보·카카오에서 확인했어요")).toBeInTheDocument();
    expect(screen.queryByText("병합 근거")).not.toBeInTheDocument();
    expect(screen.queryByText("normalized_name_and_road_address_match")).not.toBeInTheDocument();
    expect(screen.queryByText(/중복 .*병합/)).not.toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("overwritten_fields");
  });

  it("shows merge debug details only when development tools are enabled", () => {
    render(
      <ResultsView
        result={result([mergedBusiness()])}
        selectedBusinessId="merged"
        onSelectBusiness={vi.fn()}
        onToast={vi.fn()}
        enableDevTools
      />
    );

    expect(screen.getByText("병합 신뢰도")).toBeInTheDocument();
    expect(screen.getByText("very_high")).toBeInTheDocument();
    expect(screen.getByText("병합 근거")).toBeInTheDocument();
    expect(screen.getByText("normalized_name_and_road_address_match")).toBeInTheDocument();
    expect(screen.getByText(/중복 1곳 병합/)).toBeInTheDocument();
  });
});

function result(businesses: BusinessRecord[], runId = "results-test"): AnalysisResult {
  return {
    run_id: runId,
    request: {
      sido: "경상북도",
      sigungu: "경산시",
      dongs: ["하양읍", "서부2동"],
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
      total_population: 1000,
      total_20_64: 650,
      total_65_plus: 220,
      senior_ratio: 0.22,
      business_count: businesses.length,
      unresolved_business_count: 0,
      api_call_count: 0,
      completeness_status: "fixture"
    },
    population: Array.from(new Set(businesses.map((item) => item.admin_dong_name).filter(Boolean))).map((dong) =>
      population(dong as string)
    ),
    businesses,
    steps: [],
    created_at: "2026-06-14T00:00:00Z"
  };
}

function population(dong: string): AnalysisResult["population"][number] {
  return {
    sido: "경상북도",
    sigungu: "경산시",
    dong,
    admin_code: dong,
    male_20_64: 300,
    female_20_64: 350,
    male_65_plus: 100,
    female_65_plus: 120,
    male_total: 480,
    female_total: 520,
    total_population: 1000,
    completeness_status: "fixture",
    exact_age_split_available: true
  };
}

function business(
  id: string,
  name: string,
  phone: string | null,
  dong = "하양읍",
  source: BusinessRecord["sources"][number] = "SEMAS",
  keyword = "오토바이"
): BusinessRecord {
  return {
    id,
    name,
    admin_dong_name: dong,
    road_address: `경북 경산시 ${dong}`,
    category_small: "오토바이판매",
    phone,
    sources: [source],
    matched_keyword: keyword,
    searched_keyword: keyword,
    mapping_status: "confirmed_by_source"
  };
}

function mergedBusiness(): BusinessRecord {
  return {
    ...business("merged", "예시A모터스", "000-000-0000"),
    sources: ["SEMAS", "KAKAO"],
    merged_source_count: 2,
    merge_confidence: "very_high",
    merge_reason: "normalized_name_and_road_address_match",
    overwritten_fields: ["phone"],
    field_sources: { phone: "KAKAO", category_small: "SEMAS" }
  };
}
