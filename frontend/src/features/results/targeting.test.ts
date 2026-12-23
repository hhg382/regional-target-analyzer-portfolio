import { describe, expect, it } from "vitest";
import type { AnalysisResult } from "../../types";
import { buildTargetRows, sortTargetRows } from "./targeting";

const removedDensityField = ["businessesPer10k", "Seniors"].join("");

describe("targeting rows", () => {
  it("builds dong-level priority rows", () => {
    const rows = buildTargetRows(result());

    expect(rows.find((item) => item.row.dong === "하양읍")).toMatchObject({
      working: 1100,
      seniors: 500,
      businessCount: 2
    });
    expect(rows.find((item) => item.row.dong === "하양읍")).not.toHaveProperty(removedDensityField);
  });

  it("sorts priority rows by senior, working-age, and business signals", () => {
    const rows = buildTargetRows(result());

    expect(sortTargetRows(rows, "senior_desc").map((item) => item.row.dong)).toEqual(["하양읍", "서부2동", "진량읍"]);
    expect(sortTargetRows(rows, "working_desc").map((item) => item.row.dong)).toEqual(["진량읍", "하양읍", "서부2동"]);
    expect(sortTargetRows(rows, "business_asc").map((item) => item.row.dong)).toEqual(["진량읍", "서부2동", "하양읍"]);
  });
});

function result(): AnalysisResult {
  return {
    run_id: "target-test",
    request: {
      sido: "경상북도",
      sigungu: "경산시",
      dongs: ["하양읍", "서부2동", "진량읍"],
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
      total_population: 6000,
      total_20_64: 3300,
      total_65_plus: 1000,
      senior_ratio: 0.16,
      business_count: 3,
      unresolved_business_count: 0,
      api_call_count: 0,
      completeness_status: "fixture"
    },
    population: [
      population("하양읍", 1100, 500),
      population("서부2동", 900, 300),
      population("진량읍", 1300, 200)
    ],
    businesses: [
      business("1", "하양 모터스", "하양읍"),
      business("2", "하양 스쿠터", "하양읍"),
      business("3", "서부 모터스", "서부2동")
    ],
    steps: [],
    created_at: "2026-06-14T00:00:00Z"
  };
}

function population(dong: string, working: number, seniors: number): AnalysisResult["population"][number] {
  return {
    sido: "경상북도",
    sigungu: "경산시",
    dong,
    admin_code: dong,
    male_20_64: Math.round(working / 2),
    female_20_64: Math.round(working / 2),
    male_65_plus: Math.round(seniors / 2),
    female_65_plus: Math.round(seniors / 2),
    male_total: working,
    female_total: seniors,
    total_population: working + seniors,
    completeness_status: "fixture",
    exact_age_split_available: true
  };
}

function business(id: string, name: string, dong: string): AnalysisResult["businesses"][number] {
  return {
    id,
    name,
    admin_dong_name: dong,
    road_address: `경북 경산시 ${dong}`,
    sources: ["SEMAS"],
    mapping_status: "confirmed_by_source"
  };
}
