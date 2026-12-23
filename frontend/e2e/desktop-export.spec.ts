import { expect, test, type Page } from "@playwright/test";

test("desktop bridge saves Excel and opens the last export without sending paths back", async ({ page }) => {
  await installMockBridge(page, "saved");
  await mockBaseApi(page);
  await runAnalysis(page);

  await page.getByRole("button", { name: "Excel로 저장" }).click();

  await expect(page.locator(".toast")).toContainText("Excel 파일을 저장했어요");
  await expect(page.getByRole("button", { name: "파일 열기" })).toBeVisible();
  await expect(page.getByRole("button", { name: "저장 폴더 열기" })).toBeVisible();

  await page.getByRole("button", { name: "파일 열기" }).click();
  await page.getByRole("button", { name: "저장 폴더 열기" }).click();

  await expect
    .poll(() => page.evaluate(() => (window as any).__desktopExportCalls))
    .toEqual([
      { method: "save_excel_as", args: ["5"] },
      { method: "open_last_export_file", args: [] },
      { method: "open_last_export_directory", args: [] }
    ]);
});

test("desktop bridge handles native cancel and save errors", async ({ page }) => {
  await installMockBridge(page, "cancel-then-error");
  await mockBaseApi(page);
  await runAnalysis(page);

  await page.getByRole("button", { name: "Excel로 저장" }).click();
  await expect(page.locator(".toast")).toContainText("저장을 취소했어요");

  await page.getByRole("button", { name: "Excel로 저장" }).click();
  await expect(page.locator(".toast")).toContainText("Excel 파일을 저장하지 못했어요.");
  await expect(page.locator(".toast")).toContainText("저장 위치와 파일 권한을 확인해 주세요.");
});

test("browser fallback downloads Excel through the HTTP export endpoint", async ({ page }) => {
  await installDownloadSpy(page);
  const exportRequests: string[] = [];
  await mockBaseApi(page);
  await page.route("**/api/analysis/5/export/excel", (route) => {
    exportRequests.push(route.request().url());
    return route.fulfill({
      body: "xlsx",
      contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    });
  });
  await runAnalysis(page);

  await page.getByRole("button", { name: "Excel로 저장" }).click();

  await expect(page.locator(".toast")).toContainText("Excel 파일을 저장했어요");
  expect(exportRequests).toHaveLength(1);
  await expect
    .poll(() => page.evaluate(() => (window as any).__downloadClicks))
    .toEqual([
      {
        download: "경상북도_경산시_영업타깃분석_5.xlsx",
        hrefPrefix: "blob:"
      }
    ]);
  await expect(page.getByRole("button", { name: "파일 열기" })).toHaveCount(0);
});

test("desktop bridge routes GeoJSON and CSV ZIP through native save methods", async ({ page }) => {
  await installMockBridge(page, "saved");
  await mockBaseApi(page);
  await runAnalysis(page);

  await page.getByRole("button", { name: "GeoJSON으로 저장" }).click();
  await expect(page.locator(".toast")).toContainText("GeoJSON 파일을 저장했어요");
  await page.getByRole("button", { name: "CSV 묶음으로 저장" }).click();
  await expect(page.locator(".toast")).toContainText("CSV 묶음을 저장했어요");

  await expect
    .poll(() => page.evaluate(() => (window as any).__desktopExportCalls))
    .toEqual([
      { method: "save_geojson_as", args: ["5"] },
      { method: "save_csv_zip_as", args: ["5"] }
    ]);
});

async function installMockBridge(page: Page, mode: "saved" | "cancel-then-error") {
  await page.addInitScript((bridgeMode) => {
    let saveCount = 0;
    (window as any).__desktopExportCalls = [];
    function record(method: string, args: unknown[]) {
      (window as any).__desktopExportCalls.push({ method, args });
    }
    async function save(method: string, runId: string) {
      record(method, [runId]);
      saveCount += 1;
      if (bridgeMode === "cancel-then-error" && saveCount === 1) {
        return { status: "cancelled" };
      }
      if (bridgeMode === "cancel-then-error") {
        return { status: "error", message: "Excel 파일을 저장하지 못했어요." };
      }
      return {
        status: "saved",
        filename: "경상북도_경산시_영업타깃분석_5.xlsx",
        path: "C:\\Users\\tester\\Desktop\\경상북도_경산시_영업타깃분석_5.xlsx",
        directory: "C:\\Users\\tester\\Desktop"
      };
    }
    (window as any).pywebview = {
      api: {
        save_excel_as: (runId: string) => save("save_excel_as", runId),
        save_geojson_as: (runId: string) => save("save_geojson_as", runId),
        save_csv_zip_as: (runId: string) => save("save_csv_zip_as", runId),
        open_last_export_file: () => {
          record("open_last_export_file", []);
          return Promise.resolve({ status: "opened" });
        },
        open_last_export_directory: () => {
          record("open_last_export_directory", []);
          return Promise.resolve({ status: "opened" });
        }
      }
    };
  }, mode);
}

async function installDownloadSpy(page: Page) {
  await page.addInitScript(() => {
    (window as any).__downloadClicks = [];
    HTMLAnchorElement.prototype.click = function () {
      (window as any).__downloadClicks.push({
        download: this.download,
        hrefPrefix: this.href.slice(0, 5)
      });
    };
  });
}

async function runAnalysis(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "이 지역 분석하기" })).toBeEnabled();
  await page.getByRole("button", { name: "이 지역 분석하기" }).click();
  await expect(page.getByRole("heading", { name: "어느 지역을 먼저 공략하면 좋을까요?" })).toBeVisible();
}

async function mockBaseApi(page: Page) {
  await page.route("**/api/settings", (route) => route.fulfill({ json: settings() }));
  await page.route("**/api/regions/sidos", (route) => route.fulfill({ json: [{ sido: "경상북도" }] }));
  await page.route("**/api/regions/sigungu?**", (route) =>
    route.fulfill({ json: [{ sido: "경상북도", sigungu: "경산시" }] })
  );
  await page.route("**/api/regions/dongs?**", (route) =>
    route.fulfill({ json: [{ sido: "경상북도", sigungu: "경산시", dong: "하양읍" }] })
  );
  await page.route("**/api/keywords", (route) => route.fulfill({ json: { default: ["오토바이"], extended: [] } }));
  await page.route("**/api/map/kakao-key", (route) => route.fulfill({ json: { configured: false, javascriptKey: "" } }));
  await page.route("**/api/analysis", (route) => route.fulfill({ json: analysisResult() }));
}

function settings() {
  return {
    data_dir: ".local",
    log_dir: ".local/logs",
    local_server: "http://127.0.0.1:8765",
    kakao_allowed_origin: "http://localhost:8765",
    enable_naver_search: false,
    keys: ["MOIS_EXACT_AGE_SERVICE_KEY", "MOIS_POPULATION_SERVICE_KEY", "SEMAS_BUSINESS_SERVICE_KEY"].map((name) => ({
      name,
      configured: true,
      enabled: true,
      masked_value: `${name.slice(0, 4)}********`,
      status: "ok",
      message: name
    })),
    exact_age_api: connection(),
    population_api: connection(),
    semas_api: connection()
  };
}

function connection() {
  return {
    configured: true,
    credential_valid: true,
    live_verified: true,
    connection_status: "ok",
    portal_application_status: "unknown",
    portal_swagger_test: "not_checked",
    used_legacy_fallback: false
  };
}

function analysisResult() {
  return {
    run_id: "5",
    request: {
      sido: "경상북도",
      sigungu: "경산시",
      dongs: ["하양읍"],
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
      business_count: 1,
      unresolved_business_count: 0,
      api_call_count: 0,
      completeness_status: "fixture"
    },
    population: [
      {
        sido: "경상북도",
        sigungu: "경산시",
        dong: "하양읍",
        admin_code: "47290250",
        male_20_64: 300,
        female_20_64: 350,
        male_65_plus: 100,
        female_65_plus: 120,
        male_total: 480,
        female_total: 520,
        total_population: 1000,
        completeness_status: "fixture",
        exact_age_split_available: true
      }
    ],
    businesses: [
      {
        id: "b1",
        name: "하양 바이크",
        road_address: "경북 경산시 하양읍",
        admin_dong_name: "하양읍",
        category_small: "오토바이판매",
        latitude: 35.9,
        longitude: 128.8,
        phone: "000-000-0000",
        sources: ["SEMAS"],
        searched_keyword: "오토바이",
        matched_keyword: "오토바이",
        mapping_status: "confirmed_by_source"
      }
    ],
    steps: [],
    created_at: "2026-06-14T00:00:00Z"
  };
}
