import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";

const screenshotDir = "artifacts/ui-redesign";
const fakeKakaoKey = "visual-review-kakao-key";
const removedBusinessesPerTenThousandColumn = ["1만 명당", "업체"].join(" ");
const removedSeniorRatioSortLabel = `65세 이상 ${removedBusinessesPerTenThousandColumn}가 적은 순`;

test.beforeEach(() => {
  mkdirSync(screenshotDir, { recursive: true });
});

test("renders the 5174 startup screen without persistent loading overlays", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await mockAppApi(page, settings({ ready: true }), { kakaoConfigured: true });

  await page.goto("/");

  await expect(page).toHaveURL(/^http:\/\/127\.0\.0\.1:5174\//);
  await expect(page.locator("#root")).toContainText("Regional Target Analyzer");
  await expect(page.locator(".app-shell")).toBeVisible();
  await expect(page.getByRole("heading", { name: "어느 지역의 영업 기회를 볼까요?" })).toBeVisible();
  await expect(page.locator(".progress-sheet")).toHaveCount(0);
  await expect(page.locator(".modal-backdrop")).toHaveCount(0);
});

test("captures onboarding and settings setup screens", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await mockAppApi(page, settings({ ready: false }), { kakaoConfigured: false });

  await page.goto("/");

  await expect(page.getByRole("heading", { name: "지역별 영업 기회를 찾아볼까요?" })).toBeVisible();
  await expect(page.getByText("fixture")).toHaveCount(0);
  await page.screenshot({ path: `${screenshotDir}/01-onboarding.png`, fullPage: true });

  await page.getByRole("button", { name: "시작하기" }).click();
  await expect(page.getByRole("dialog", { name: "데이터 연결" })).toBeVisible();
  await expect(page.locator("#public-data-key")).toHaveAttribute("type", "password");
  await page.screenshot({ path: `${screenshotDir}/02-settings.png`, fullPage: true });
});

test("captures analysis and results screens across desktop sizes", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await mockAppApi(page, settings({ ready: true }), { kakaoConfigured: true });
  await mockKakaoSdk(page);

  await page.goto("/");

  await expect(page.getByRole("heading", { name: "어느 지역의 영업 기회를 볼까요?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "이 지역 분석하기" })).toBeVisible();
  await expect(page.getByLabel("개발용 데이터 모드")).toHaveCount(0);
  await expect(page.getByText("개발 설정")).toHaveCount(0);
  await expect(page.getByText("저장된 최신 데이터 사용")).toHaveCount(0);
  await page.screenshot({ path: `${screenshotDir}/03-analysis.png`, fullPage: true });

  await page.getByRole("button", { name: "이 지역 분석하기" }).click();
  await expect(page.getByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).toBeVisible();
  await expect(page.getByLabel("핵심 요약").locator(".metric-card")).toHaveCount(4);
  await expect(page.getByRole("columnheader", { name: removedBusinessesPerTenThousandColumn })).toHaveCount(0);
  await expect(page.locator("#target-sort option")).toHaveText([
    "65세 이상 인구가 많은 순",
    "20~64세 인구가 많은 순",
    "관련 업체가 적은 순"
  ]);
  await expect(page.locator("#target-sort option", { hasText: removedSeniorRatioSortLabel })).toHaveCount(0);
  await expect(page.locator(".target-table thead th")).toHaveCount(5);
  await page.locator("#target-sort").selectOption("business_asc");
  await expect(page.locator(".target-table tbody tr").first().locator("td").nth(1)).toHaveText("서부2동");
  await page.locator("#target-sort").selectOption("working_desc");
  await expect(page.locator(".target-table tbody tr").first().locator("td").nth(1)).toHaveText("하양읍");
  await page.locator("#target-sort").selectOption("senior_desc");
  await expect(page.locator(".target-table tbody tr").first().locator("td").nth(1)).toHaveText("하양읍");
  await expect(page.getByRole("columnheader", { name: "남성/여성 상세" })).toHaveCount(0);
  await page.getByRole("button", { name: "남성/여성 상세 보기" }).click();
  await expect(page.getByRole("columnheader", { name: "남성/여성 상세" })).toBeVisible();
  await expect(page.locator(".target-table thead th")).toHaveCount(6);
  await expect(page.getByText(fakeKakaoKey)).toHaveCount(0);
  await expect(page.locator(".toast")).toHaveCount(0, { timeout: 4_000 });
  await page.screenshot({ path: `${screenshotDir}/04-results.png`, fullPage: true });

  await page.setViewportSize({ width: 1024, height: 768 });
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1))
    .toBe(true);
  await page.screenshot({ path: `${screenshotDir}/05-results-1024.png`, fullPage: true });
});

test("shows long-running analysis loading feedback", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.clock.install({ time: new Date("2026-06-14T00:00:00Z") });
  await mockAppApi(page, settings({ ready: true }), { kakaoConfigured: true, analysisDelayMs: 4_000 });
  await mockKakaoSdk(page);

  await page.goto("/");
  await page.getByRole("button", { name: "이 지역 분석하기" }).click();

  const panel = page.getByRole("status");
  await expect(panel).toContainText("지역 데이터를 분석하고 있어요");
  await expect(panel).toContainText("인구와 관련 업체를 함께 확인하고 있어요.");
  await expect(panel).toContainText("0초 동안 확인하고 있어요");
  await expect(page.getByRole("progressbar", { name: "분석 진행 중" })).toBeVisible();
  await expect(page.locator(".progress-bar-indicator")).toBeVisible();
  await expect(panel).not.toContainText(/%|80% 완료|곧 완료|남은 시간 10초|상가정보 완료/);
  await page.screenshot({ path: `${screenshotDir}/analysis-loading.png`, fullPage: true });

  await page.clock.runFor(1000);
  await expect(panel).toContainText("1초 동안 확인하고 있어요");

  await page.clock.runFor(59_000);
  await expect(panel).toContainText("분석은 계속 진행 중이에요. 창을 닫지 말아 주세요.");
  await page.screenshot({ path: `${screenshotDir}/analysis-loading-long.png`, fullPage: true });

  await expect(panel).toBeHidden({ timeout: 6_000 });
  await expect(page.getByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).toBeVisible();
});

test("keeps the selected business dong label visible in narrow panels", async ({ page }) => {
  mkdirSync(screenshotDir, { recursive: true });
  await mockAppApi(page, settings({ ready: true }), { kakaoConfigured: true });
  await mockKakaoSdk(page);

  for (const viewport of [
    { width: 1440, height: 900, screenshot: `${screenshotDir}/business-filter-dong-visible.png` },
    { width: 1280, height: 800, screenshot: `${screenshotDir}/business-filter-narrow-panel.png` },
    { width: 1024, height: 768, screenshot: null }
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await page.goto("/");
    await page.getByRole("button", { name: "이 지역 분석하기" }).click();
    await expect(page.getByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).toBeVisible();

    const layout = await page.locator(".business-panel").evaluate((panel) => {
      const filters = panel.querySelector(".business-filters");
      return {
        panelWidth: panel.getBoundingClientRect().width,
        columnCount: filters
          ? window.getComputedStyle(filters).gridTemplateColumns.split(/\s+/).filter(Boolean).length
          : 0
      };
    });
    const expectedColumns = layout.panelWidth <= 440 ? 1 : layout.panelWidth <= 680 ? 2 : viewport.width <= 1024 ? 1 : 4;
    expect(layout.columnCount).toBe(expectedColumns);

    const dongSelect = page.getByLabel("읍면동 필터");
    await dongSelect.selectOption("하양읍");
    await expect(dongSelect).toHaveValue("하양읍");
    await expect
      .poll(() => dongSelect.evaluate((element) => (element as HTMLSelectElement).selectedOptions[0]?.textContent))
      .toBe("하양읍");
    await expect(page.getByText("하양읍 업체 2곳")).toBeVisible();

    await page.getByLabel("출처 필터").selectOption("SEMAS");
    await expect(dongSelect).toHaveValue("하양읍");
    await expect(page.getByText("하양읍 업체 2곳")).toBeVisible();

    if (viewport.screenshot) {
      await page.screenshot({ path: viewport.screenshot, fullPage: true });
    }
  }
});

test("captures actionable API error guidance", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await mockAppApi(page, settings({ ready: true }), { kakaoConfigured: false, analysisStatus: 403 });

  await page.goto("/");
  await page.getByRole("button", { name: "이 지역 분석하기" }).click();

  await expect(page.getByRole("alert")).toContainText("활용 신청 승인을 확인해 주세요");
  await page.screenshot({ path: `${screenshotDir}/06-error-guidance.png`, fullPage: true });
});

async function mockAppApi(
  page: Page,
  settingsPayload: unknown,
  options: { kakaoConfigured: boolean; analysisStatus?: number; analysisDelayMs?: number }
) {
  await page.route("**/api/settings", (route) => {
    if (route.request().method() === "PUT") return route.fulfill({ json: settings({ ready: true }) });
    return route.fulfill({ json: settingsPayload });
  });
  await page.route("**/api/settings/test", (route) => route.fulfill({ json: settings({ ready: true }) }));
  await page.route("**/api/settings/*", (route) => route.fulfill({ json: settings({ ready: false }) }));
  await page.route("**/api/regions/sidos", (route) => route.fulfill({ json: [{ sido: "경상북도" }] }));
  await page.route("**/api/regions/sigungu?**", (route) =>
    route.fulfill({ json: [{ sido: "경상북도", sigungu: "경산시" }] })
  );
  await page.route("**/api/regions/dongs?**", (route) =>
    route.fulfill({
      json: [
        { sido: "경상북도", sigungu: "경산시", dong: "서부2동", admin_code: "47290520" },
        { sido: "경상북도", sigungu: "경산시", dong: "하양읍", admin_code: "47290250" }
      ]
    })
  );
  await page.route("**/api/keywords", (route) =>
    route.fulfill({ json: { default: ["오토바이", "전기스쿠터"], extended: ["배터리 교체"] } })
  );
  await page.route("**/api/map/kakao-key", (route) =>
    route.fulfill({ json: { configured: options.kakaoConfigured, javascriptKey: options.kakaoConfigured ? fakeKakaoKey : "" } })
  );
  await page.route("**/api/analysis", async (route) => {
    if (options.analysisDelayMs) {
      await new Promise((resolve) => setTimeout(resolve, options.analysisDelayMs));
    }
    if (options.analysisStatus) {
      return route.fulfill({ status: options.analysisStatus, body: "HTTP 403 Forbidden" });
    }
    return route.fulfill({ json: analysisResult() });
  });
}

async function mockKakaoSdk(page: Page) {
  await page.route("https://dapi.kakao.com/v2/maps/sdk.js?**", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `
        window.kakao = { maps: {
          load: function(cb) { cb(); },
          LatLng: function(lat, lng) { this.lat = lat; this.lng = lng; },
          LatLngBounds: function() { this.points = []; this.extend = function(point) { this.points.push(point); }; },
          Map: function(container) { this.container = container; this.setBounds = function() {}; this.panTo = function() {}; },
          Marker: function() {},
          MarkerClusterer: function() { this.addMarkers = function() {}; },
          InfoWindow: function() { this.open = function() {}; },
          event: { addListener: function() {} }
        }};
      `
    })
  );
}

function settings({ ready }: { ready: boolean }) {
  const keys = ready
    ? ["MOIS_EXACT_AGE_SERVICE_KEY", "MOIS_POPULATION_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY", "KAKAO_JAVASCRIPT_KEY"]
    : [];
  return {
    data_dir: ".local",
    log_dir: ".local/logs",
    local_server: "http://127.0.0.1:8765",
    kakao_allowed_origin: "http://localhost:8765",
    enable_naver_search: false,
    keys: keys.map((name) => ({
      name,
      configured: true,
      enabled: true,
      masked_value: `${name.slice(0, 4)}********`,
      status: "ok",
      message: name
    })),
    exact_age_api: connection(ready),
    population_api: connection(ready),
    semas_api: connection(ready)
  };
}

function connection(ready: boolean) {
  return {
    configured: ready,
    credential_valid: ready,
    live_verified: ready,
    connection_status: ready ? "ok" : "missing",
    portal_application_status: "unknown",
    portal_swagger_test: "not_checked",
    used_legacy_fallback: false
  };
}

function analysisResult() {
  const businesses = [
    business("b1", "예시A모터스", "서부2동", "오토바이", 35.825, 128.741),
    business("b2", "하양 전기스쿠터", "하양읍", "전기스쿠터", 35.913, 128.82),
    business("b3", "하양 바이크", "하양읍", "오토바이", 35.915, 128.822),
    business("b4", "진량 바이크", "진량읍", "오토바이", 35.875, 128.811, "KAKAO"),
    business("b5", "압량 모빌리티", "압량읍", "전기스쿠터", 35.842, 128.762, "KAKAO"),
    business("b6", "동부 모터스", "동부동", "오토바이", 35.831, 128.752),
    business("b7", "수성 모터스", "수성4가동", "오토바이", 35.861, 128.632, "KAKAO"),
    business("b8", "상인 바이크", "상인2동", "전기스쿠터", 35.817, 128.542, "KAKAO"),
    business("b9", "정관 스쿠터", "정관읍", "전기스쿠터", 35.321, 129.176)
  ];

  return {
    run_id: "visual-review",
    request: {
      sido: "경상북도",
      sigungu: "경산시",
      dongs: ["서부2동", "하양읍"],
      keywords: ["오토바이", "전기스쿠터"],
      mode: "live",
      resident_category: "1",
      use_extended_keywords: false,
      use_cache: true,
      force_refresh: false,
      include_naver: false,
      include_semas: true,
      include_kakao: true
    },
    summary: {
      total_population: 3000,
      total_20_64: 1700,
      total_65_plus: 640,
      senior_ratio: 0.213,
      business_count: businesses.length,
      unresolved_business_count: 0,
      api_call_count: 3,
      data_reference_date: "2026-05",
      completeness_status: "complete"
    },
    population: [
      population("서부2동", 1000, 320, 340, 110, 130),
      population("하양읍", 2000, 520, 520, 180, 220)
    ],
    businesses,
    steps: [
      step("행정동 성별 연령별 주민등록 인구", "POPULATION", "complete", 2),
      step("소상공인 상가정보", "SEMAS", "complete", 3),
      step("카카오 장소 검색", "KAKAO", "complete_within_exposed_results", 6)
    ],
    created_at: "2026-06-14T00:00:00Z"
  };
}

function population(
  dong: string,
  total: number,
  male_20_64: number,
  female_20_64: number,
  male_65_plus: number,
  female_65_plus: number
) {
  return {
    sido: "경상북도",
    sigungu: "경산시",
    dong,
    admin_code: dong,
    reference_month: "2026-05",
    male_20_64,
    female_20_64,
    male_65_plus,
    female_65_plus,
    male_total: Math.round(total * 0.49),
    female_total: Math.round(total * 0.51),
    total_population: total,
    completeness_status: "complete",
    exact_age_split_available: true
  };
}

function business(
  id: string,
  name: string,
  dong: string,
  keyword: string,
  latitude: number,
  longitude: number,
  source = "SEMAS"
) {
  return {
    id,
    name,
    road_address: `경북 경산시 ${dong} 검토로 1`,
    admin_dong_name: dong,
    category_small: "오토바이판매",
    latitude,
    longitude,
    phone: "000-000-0000",
    sources: [source],
    searched_keyword: keyword,
    matched_keyword: keyword,
    mapping_status: "confirmed_by_source"
  };
}

function step(name: string, source: string, status: string, count: number) {
  return {
    name,
    source,
    status,
    requested_count: count,
    collected_count: count,
    saved_count: count,
    failed_count: 0,
    page_count: 1,
    retry_count: 0,
    completeness: status
  };
}
