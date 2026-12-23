import { describe, expect, it } from "vitest";
import { emptyBusinessFilters, filterBusinesses } from "./filters";
import type { BusinessRecord } from "./types";

const businesses: BusinessRecord[] = [
  {
    id: "1",
    name: "예시A모터스",
    admin_dong_name: "하양읍",
    road_address: "경상북도 경산시 하양읍 가상도로 A",
    phone: "053",
    link_url: null,
    sources: ["SEMAS"],
    matched_keyword: "오토바이",
    mapping_status: "confirmed_by_source"
  },
  {
    id: "2",
    name: "예시D 전기자전거",
    admin_dong_name: "행정동 미확정",
    road_address: "경상북도 경산시 가상도로 D",
    phone: null,
    link_url: "https://example.invalid",
    sources: ["NAVER"],
    matched_keyword: "전기자전거",
    mapping_status: "unresolved"
  }
];

describe("filterBusinesses", () => {
  it("filters by dong and source", () => {
    expect(filterBusinesses(businesses, { ...emptyBusinessFilters, dong: "하양읍", source: "SEMAS" })).toHaveLength(1);
  });

  it("filters unresolved only", () => {
    const result = filterBusinesses(businesses, { ...emptyBusinessFilters, unresolvedOnly: true });
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe("2");
  });

  it("supports text query", () => {
    expect(filterBusinesses(businesses, { ...emptyBusinessFilters, query: "가상도로 D" })[0].name).toContain("예시D");
  });
});

