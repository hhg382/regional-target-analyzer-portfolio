import type { BusinessRecord } from "./types";

export interface BusinessFilters {
  dong: string;
  keyword: string;
  source: string;
  query: string;
  phoneOnly: boolean;
  linkOnly: boolean;
  unresolvedOnly: boolean;
}

export const emptyBusinessFilters: BusinessFilters = {
  dong: "",
  keyword: "",
  source: "",
  query: "",
  phoneOnly: false,
  linkOnly: false,
  unresolvedOnly: false
};

export function filterBusinesses(businesses: BusinessRecord[], filters: BusinessFilters): BusinessRecord[] {
  const query = filters.query.trim().toLowerCase();
  return businesses.filter((business) => {
    if (filters.dong && business.admin_dong_name !== filters.dong) return false;
    if (filters.keyword && business.matched_keyword !== filters.keyword && business.searched_keyword !== filters.keyword) {
      return false;
    }
    if (filters.source && !business.sources.includes(filters.source)) return false;
    if (filters.phoneOnly && !business.phone) return false;
    if (filters.linkOnly && !(business.homepage_url || business.link_url)) return false;
    if (filters.unresolvedOnly && business.mapping_status !== "unresolved") return false;
    if (query) {
      const haystack = [
        business.name,
        business.road_address,
        business.lot_address,
        business.admin_dong_name,
        business.category_small,
        business.category_medium
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });
}

