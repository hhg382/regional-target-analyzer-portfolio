import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";

const fakeKey = "playwright-test-kakao-key";

async function mockBaseApi(
  page: Page,
  kakaoKey: { configured: boolean; javascriptKey: string },
  businesses = defaultBusinesses()
) {
  await page.route("**/api/settings", (route) =>
    route.fulfill({
      json: {
        data_dir: ".local",
        log_dir: ".local/logs",
        local_server: "http://127.0.0.1:8765",
        kakao_allowed_origin: "http://localhost:8765",
        enable_naver_search: false,
        keys: [
          {
            name: "MOIS_EXACT_AGE_SERVICE_KEY",
            configured: true,
            enabled: true,
            masked_value: "mois********",
            status: "ok",
            message: "단일 연령 인구 API 키"
          },
          {
            name: "MOIS_POPULATION_SERVICE_KEY",
            configured: true,
            enabled: true,
            masked_value: "mois********",
            status: "ok",
            message: "통·반 인구 검증 API 키"
          },
          {
            name: "SEMAS_BUSINESS_SERVICE_KEY",
            configured: true,
            enabled: true,
            masked_value: "sema********",
            status: "ok",
            message: "상가정보 API 키"
          },
          {
            name: "KAKAO_JAVASCRIPT_KEY",
            configured: true,
            enabled: true,
            masked_value: "kaka********",
            status: "ok",
            message: "Kakao JavaScript 키"
          }
        ],
        exact_age_api: {
          configured: true,
          credential_valid: true,
          live_verified: true,
          connection_status: "ok",
          portal_application_status: "unknown",
          portal_swagger_test: "not_checked",
          used_legacy_fallback: false
        },
        population_api: {
          configured: true,
          credential_valid: true,
          live_verified: true,
          connection_status: "ok",
          portal_application_status: "unknown",
          portal_swagger_test: "not_checked",
          used_legacy_fallback: false
        },
        semas_api: {
          configured: true,
          credential_valid: true,
          live_verified: true,
          connection_status: "ok",
          portal_application_status: "unknown",
          portal_swagger_test: "not_checked",
          used_legacy_fallback: false
        }
      }
    })
  );
  await page.route("**/api/regions/sidos", (route) => route.fulfill({ json: [{ sido: "경상북도" }] }));
  await page.route("**/api/regions/sigungu?**", (route) =>
    route.fulfill({ json: [{ sido: "경상북도", sigungu: "경산시" }] })
  );
  await page.route("**/api/regions/dongs?**", (route) =>
    route.fulfill({ json: [{ sido: "경상북도", sigungu: "경산시", dong: "서부2동" }] })
  );
  await page.route("**/api/keywords", (route) =>
    route.fulfill({ json: { default: ["오토바이"], extended: ["전기스쿠터"] } })
  );
  await page.route("**/api/map/kakao-key", (route) => route.fulfill({ json: kakaoKey }));
  await page.route("**/api/analysis", (route) =>
    route.fulfill({
      json: {
        run_id: "1",
        request: {
          sido: "경상북도",
          sigungu: "경산시",
          dongs: ["서부2동"],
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
          api_call_count: 1,
          data_reference_date: "2026-03",
          completeness_status: "fixture"
        },
        population: [
          {
            sido: "경상북도",
            sigungu: "경산시",
            dong: "서부2동",
            admin_code: "47290520",
            reference_month: "2026-03",
            male_20_64: 300,
            female_20_64: 350,
            male_65_plus: 100,
            female_65_plus: 120,
            male_total: 480,
            female_total: 520,
            total_population: 1000,
            completeness_status: "fixture"
          }
        ],
        businesses,
        steps: [
          {
            name: "소상공인 상가정보",
            source: "SEMAS",
            status: "fixture",
            requested_count: 1,
            collected_count: 1,
            saved_count: 1,
            failed_count: 0,
            page_count: 1,
            retry_count: 0,
            completeness: "fixture"
          }
        ],
        created_at: "2026-06-14T00:00:00Z"
      }
    })
  );
}

async function runAnalysis(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("button", { name: /이 지역 분석하기/ })).toBeEnabled();
  await page.getByRole("button", { name: /이 지역 분석하기/ }).click();
}

test("Kakao map creates map, marker, and clusterer without exposing the key on screen", async ({ page }) => {
  await mockBaseApi(page, { configured: true, javascriptKey: fakeKey });
  await mockInteractiveKakaoSdk(page);

  await runAnalysis(page);
  await expect(page.locator(".map-state")).toHaveCount(0);
  await expect(page.getByText(fakeKey)).toHaveCount(0);
  await expect(page.locator(".map-canvas")).toHaveCount(1);
  await expect
    .poll(() => page.evaluate(() => (window as any).__kakaoE2E))
    .toMatchObject({ sdkLoaded: true, maps: 1, markers: 1, clusterers: 1, clusteredMarkers: 1 });
  await page.screenshot({ path: "test-results/kakao-map-ready.png", fullPage: true });
});

test("Kakao marker and list selection preserve the current zoom and avoid full bounds reset", async ({ page }) => {
  mkdirSync("artifacts/ui-redesign", { recursive: true });
  await mockBaseApi(page, { configured: true, javascriptKey: fakeKey }, [
    {
      id: "b2",
      name: "하양 스쿠터",
      road_address: "경북 경산시 하양읍 대학로 2",
      admin_dong_name: "서부2동",
      category_small: "오토바이판매",
      latitude: 35.835,
      longitude: 128.751,
      phone: null,
      sources: ["SEMAS", "KAKAO"],
      searched_keyword: "오토바이",
      matched_keyword: "오토바이",
      merge_confidence: "very_high",
      merge_reason: "normalized_name_and_road_address_match",
      overwritten_fields: ["phone"],
      field_sources: { phone: "KAKAO" },
      mapping_status: "confirmed_by_source"
    },
    {
      id: "b1",
      name: "예시A모터스",
      road_address: "경북 경산시 대학로 1",
      admin_dong_name: "서부2동",
      category_small: "오토바이판매",
      latitude: 35.825,
      longitude: 128.741,
      phone: "000-000-0000",
      sources: ["SEMAS"],
      searched_keyword: "오토바이",
      matched_keyword: "오토바이",
      mapping_status: "confirmed_by_source"
    }
  ]);
  await mockInteractiveKakaoSdk(page);

  await runAnalysis(page);
  await expect
    .poll(() => page.evaluate(() => (window as any).__kakaoE2E))
    .toMatchObject({ sdkLoaded: true, maps: 1, markers: 2, clusterers: 1, clusteredMarkers: 2, setBounds: 1 });

  await expect(withinBusinessList(page).nth(0)).toContainText("예시A모터스");
  await page.screenshot({ path: "artifacts/ui-redesign/business-phone-sorted.png", fullPage: true });

  const before = await page.evaluate(() => {
    const sdk = (window as any).__kakaoE2E;
    sdk.map.setLevel(3);
    return { maps: sdk.maps, setBounds: sdk.setBounds, level: sdk.map.getLevel(), infoOpens: sdk.infoOpens };
  });

  await page.evaluate(() => (window as any).__kakaoE2E.markerInstances[0].__listeners.click());
  await expect(page.getByRole("heading", { name: "예시A모터스" })).toBeVisible();
  const afterMarkerClick = await page.evaluate(() => {
    const sdk = (window as any).__kakaoE2E;
    return { maps: sdk.maps, setBounds: sdk.setBounds, level: sdk.map.getLevel(), infoOpens: sdk.infoOpens };
  });

  expect(afterMarkerClick.maps).toBe(before.maps);
  expect(afterMarkerClick.setBounds).toBe(before.setBounds);
  expect(afterMarkerClick.level).toBe(before.level);
  expect(afterMarkerClick.infoOpens).toBeGreaterThan(before.infoOpens);
  await page.screenshot({ path: "artifacts/ui-redesign/map-marker-selected.png", fullPage: true });

  await page.getByRole("button", { name: /하양 스쿠터/ }).click();
  await expect(page.getByRole("heading", { name: "하양 스쿠터" })).toBeVisible();
  await expect(page.getByText("상가정보·카카오에서 확인했어요")).toBeVisible();
  await expect(page.getByText("normalized_name_and_road_address_match")).toHaveCount(0);
  await expect(page.getByText("병합 근거")).toHaveCount(0);
  const afterListClick = await page.evaluate(() => {
    const sdk = (window as any).__kakaoE2E;
    return { maps: sdk.maps, setBounds: sdk.setBounds, level: sdk.map.getLevel(), infoOpens: sdk.infoOpens };
  });

  expect(afterListClick.maps).toBe(before.maps);
  expect(afterListClick.setBounds).toBe(before.setBounds);
  expect(afterListClick.level).toBe(before.level);
  expect(afterListClick.infoOpens).toBeGreaterThan(afterMarkerClick.infoOpens);
  await page.screenshot({ path: "artifacts/ui-redesign/merged-business-clean-detail.png", fullPage: true });
});

test("Kakao SDK load failure is visible and can be retried in the same session", async ({ page }) => {
  await mockBaseApi(page, { configured: true, javascriptKey: fakeKey });
  await page.route("https://dapi.kakao.com/v2/maps/sdk.js?**", (route) => route.abort("failed"));

  await runAnalysis(page);
  await expect(page.getByText(/카카오 지도를 불러오지 못했습니다/)).toBeVisible();
  await expect(page.getByText(fakeKey)).toHaveCount(0);

  await page.unroute("https://dapi.kakao.com/v2/maps/sdk.js?**");
  await mockInteractiveKakaoSdk(page);
  await page.getByRole("button", { name: "지도 다시 불러오기" }).click();

  await expect(page.locator(".map-state")).toHaveCount(0);
  await expect
    .poll(() => page.evaluate(() => (window as any).__RTA_KAKAO_MAP_STATUS__))
    .toMatchObject({ sdkLoaded: true, mapCreated: true, markerCount: 1, clustererCreated: true });
});

function defaultBusinesses() {
  return [
    {
      id: "b1",
      name: "예시A모터스",
      road_address: "경북 경산시 대학로 1",
      admin_dong_name: "서부2동",
      category_small: "오토바이판매",
      latitude: 35.825,
      longitude: 128.741,
      sources: ["SEMAS"],
      searched_keyword: "오토바이",
      matched_keyword: "오토바이",
      mapping_status: "confirmed_by_source"
    }
  ];
}

async function mockInteractiveKakaoSdk(page: Page) {
  await page.route("https://dapi.kakao.com/v2/maps/sdk.js?**", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `
        window.__kakaoE2E = {
          sdkLoaded: false,
          maps: 0,
          markers: 0,
          clusterers: 0,
          clusteredMarkers: 0,
          setBounds: 0,
          panTo: 0,
          infoOpens: 0,
          infoCloses: 0,
          markerInstances: [],
          map: null
        };
        function readLat(point) { return typeof point.getLat === "function" ? point.getLat() : point.lat; }
        function readLng(point) { return typeof point.getLng === "function" ? point.getLng() : point.lng; }
        window.kakao = { maps: {
          load: function(cb) { window.__kakaoE2E.sdkLoaded = true; cb(); },
          LatLng: function(lat, lng) {
            this.lat = lat;
            this.lng = lng;
            this.getLat = function() { return this.lat; };
            this.getLng = function() { return this.lng; };
          },
          LatLngBounds: function() {
            this.points = [];
            this.extend = function(point) { this.points.push(point); };
            this.contain = function(point) {
              if (this.points.length === 0) return false;
              var lats = this.points.map(readLat);
              var lngs = this.points.map(readLng);
              return readLat(point) >= Math.min.apply(null, lats)
                && readLat(point) <= Math.max.apply(null, lats)
                && readLng(point) >= Math.min.apply(null, lngs)
                && readLng(point) <= Math.max.apply(null, lngs);
            };
            this.getSouthWest = function() {
              var lats = this.points.map(readLat);
              var lngs = this.points.map(readLng);
              return new window.kakao.maps.LatLng(Math.min.apply(null, lats), Math.min.apply(null, lngs));
            };
            this.getNorthEast = function() {
              var lats = this.points.map(readLat);
              var lngs = this.points.map(readLng);
              return new window.kakao.maps.LatLng(Math.max.apply(null, lats), Math.max.apply(null, lngs));
            };
          },
          Map: function(container, options) {
            window.__kakaoE2E.maps += 1;
            this.container = container;
            this.level = options.level;
            this.bounds = null;
            this.getLevel = function() { return this.level; };
            this.setLevel = function(level) { this.level = level; };
            this.setBounds = function(bounds) {
              window.__kakaoE2E.setBounds += 1;
              this.bounds = bounds;
              this.level = 9;
            };
            this.getBounds = function() { return this.bounds; };
            this.panTo = function(position) {
              window.__kakaoE2E.panTo += 1;
              this.center = position;
            };
            window.__kakaoE2E.map = this;
          },
          Marker: function(options) {
            window.__kakaoE2E.markers += 1;
            this.options = options;
            this.__listeners = {};
            this.setMap = function(map) { this.map = map; };
            window.__kakaoE2E.markerInstances.push(this);
          },
          MarkerClusterer: function() {
            window.__kakaoE2E.clusterers += 1;
            this.addMarkers = function(markers) { window.__kakaoE2E.clusteredMarkers += markers.length; };
            this.clear = function() { window.__kakaoE2E.clusteredMarkers = 0; };
          },
          InfoWindow: function() {
            this.open = function() { window.__kakaoE2E.infoOpens += 1; };
            this.close = function() { window.__kakaoE2E.infoCloses += 1; };
          },
          event: {
            addListener: function(marker, type, handler) { marker.__listeners[type] = handler; },
            removeListener: function(marker, type) { delete marker.__listeners[type]; }
          }
        }};
      `
    })
  );
}

function withinBusinessList(page: Page) {
  return page.locator(".business-list .business-row");
}
