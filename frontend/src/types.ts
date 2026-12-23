export type CompletenessStatus =
  | "complete"
  | "complete_within_exposed_results"
  | "partial"
  | "limited"
  | "failed"
  | "cancelled"
  | "cached"
  | "fixture";

export type MappingStatus =
  | "confirmed_by_source"
  | "confirmed_by_kakao"
  | "inferred_by_name"
  | "unresolved"
  | "conflict"
  | "outside_requested_region";

export interface RegionItem {
  sido: string;
  sigungu?: string | null;
  dong?: string | null;
  admin_code?: string | null;
  latitude?: number | null;
  longitude?: number | null;
}

export interface ApiKeyStatus {
  name: string;
  configured: boolean;
  enabled: boolean;
  masked_value: string;
  status: "unchecked" | "ok" | "failed" | "missing";
  message?: string | null;
}

export interface ApiConnectionStatus {
  configured: boolean;
  credential_valid?: boolean | null;
  live_verified: boolean;
  connection_status: "unchecked" | "ok" | "failed" | "missing";
  last_checked_at?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  diagnosis?: string | null;
  portal_application_status: "unknown" | "applied" | "approved" | "rejected";
  portal_swagger_test: "not_checked" | "succeeded" | "failed";
  used_legacy_fallback: boolean;
}

export interface SettingsStatus {
  data_dir: string;
  log_dir: string;
  local_server: string;
  kakao_allowed_origin: string;
  enable_naver_search: boolean;
  keys: ApiKeyStatus[];
  exact_age_api: ApiConnectionStatus;
  population_api: ApiConnectionStatus;
  semas_api: ApiConnectionStatus;
}

export interface AnalysisRequest {
  sido: string;
  sigungu: string;
  dongs: string[];
  keywords: string[];
  mode: "fixture" | "live";
  resident_category: "1" | "2";
  use_extended_keywords: boolean;
  use_cache: boolean;
  force_refresh: boolean;
  include_naver: boolean;
  include_semas: boolean;
  include_kakao: boolean;
}

export interface MapBounds {
  sw_lat: number;
  sw_lng: number;
  ne_lat: number;
  ne_lng: number;
}

export interface MapAreaSearchRequest {
  base_run_id?: string | null;
  request: AnalysisRequest;
  bounds: MapBounds;
}

export interface PopulationSourceProvenance {
  source_id: string;
  source_name: string;
  source_type: string;
  dataset_id: string;
  base_date?: string | null;
  collected_at?: string | null;
  data_mode: string;
  exact_age_split_available: boolean;
  resident_category?: string | null;
  region_code?: string | null;
}

export interface PopulationDong {
  sido: string;
  sigungu: string;
  dong: string;
  admin_code?: string | null;
  reference_month?: string | null;
  male_20_64: number;
  female_20_64: number;
  male_65_plus: number;
  female_65_plus: number;
  male_total: number;
  female_total: number;
  total_population: number;
  completeness_status: CompletenessStatus;
  population_structure_source?: PopulationSourceProvenance | null;
  exact_age_source?: PopulationSourceProvenance | null;
  exact_age_split_available: boolean;
  exact_age_dataset_id?: string | null;
  population_structure_dataset_id?: string | null;
}

export interface BusinessRecord {
  id: string;
  name: string;
  lot_address?: string | null;
  road_address?: string | null;
  admin_dong_name?: string | null;
  category_medium?: string | null;
  category_small?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  phone?: string | null;
  homepage_url?: string | null;
  link_url?: string | null;
  link_type?: string | null;
  kakao_place_url?: string | null;
  naver_link_url?: string | null;
  kakao_category?: string | null;
  naver_category?: string | null;
  sources: string[];
  primary_source?: string | null;
  merged_source_count?: number;
  merge_confidence?: string | null;
  merge_reason?: string | null;
  overwritten_fields?: string[];
  field_sources?: Record<string, string>;
  searched_keyword?: string | null;
  matched_keyword?: string | null;
  matched_field?: string | null;
  mapping_status: MappingStatus;
  collected_at?: string | null;
}

export interface CollectionStepResult {
  name: string;
  source: string;
  status: CompletenessStatus;
  requested_count: number;
  collected_count: number;
  saved_count: number;
  failed_count: number;
  page_count: number;
  retry_count: number;
  data_reference_date?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  completeness?: CompletenessStatus | null;
  message?: string | null;
}

export interface AnalysisSummary {
  total_population: number;
  total_20_64: number;
  total_65_plus: number;
  senior_ratio: number;
  business_count: number;
  unresolved_business_count: number;
  api_call_count: number;
  data_reference_date?: string | null;
  completeness_status: CompletenessStatus;
}

export interface AnalysisResult {
  run_id: string;
  request: AnalysisRequest;
  summary: AnalysisSummary;
  population: PopulationDong[];
  businesses: BusinessRecord[];
  steps: CollectionStepResult[];
  created_at: string;
}
