import type { AnalysisResult, PopulationDong } from "../../types";

export type TargetSort =
  | "senior_desc"
  | "working_desc"
  | "business_asc";

export interface TargetRow {
  row: PopulationDong;
  working: number;
  seniors: number;
  businessCount: number;
}

export function buildTargetRows(result: AnalysisResult | null): TargetRow[] {
  if (!result) return [];
  const businessCount = new Map<string, number>();
  result.businesses.forEach((business) => {
    if (!business.admin_dong_name) return;
    businessCount.set(business.admin_dong_name, (businessCount.get(business.admin_dong_name) || 0) + 1);
  });
  return result.population.map((row) => {
    const seniors = row.male_65_plus + row.female_65_plus;
    const working = row.male_20_64 + row.female_20_64;
    const count = businessCount.get(row.dong) || 0;
    return {
      row,
      working,
      seniors,
      businessCount: count
    };
  });
}

export function sortTargetRows(rows: TargetRow[], sort: TargetSort): TargetRow[] {
  return [...rows].sort((a, b) => {
    if (sort === "working_desc") return b.working - a.working;
    if (sort === "business_asc") return a.businessCount - b.businessCount || b.seniors - a.seniors;
    return b.seniors - a.seniors;
  });
}
