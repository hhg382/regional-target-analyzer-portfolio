import { useEffect, useMemo, useRef, useState } from "react";
import { MapPin, RotateCcw, Search } from "lucide-react";
import { api } from "./api";
import type { BusinessRecord, MapBounds } from "./types";

declare global {
  interface Window {
    kakao?: any;
    __RTA_KAKAO_MAP_STATUS__?: {
      sdkLoaded: boolean;
      mapCreated: boolean;
      markerCount: number;
      clustererCreated: boolean;
      clusteredMarkerCount: number;
      mapCreateCount?: number;
      setBoundsCount?: number;
      infoWindowOpenCount?: number;
      lastLevel?: number;
      lastError?: string;
    };
    __RTA_KAKAO_MAP_TEST__?: {
      triggerMarkerClick: (id?: string) => boolean;
    };
  }
}

interface Props {
  businesses: BusinessRecord[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onSearchBounds?: (bounds: MapBounds) => void;
  searchBusy?: boolean;
}

let kakaoLoader: Promise<void> | null = null;
const KAKAO_SDK_TIMEOUT_MS = 15_000;
const KAKAO_SDK_SCRIPT_SELECTOR = "script[data-rta-kakao-sdk]";

function updateKakaoStatus(update: Partial<NonNullable<Window["__RTA_KAKAO_MAP_STATUS__"]>>) {
  window.__RTA_KAKAO_MAP_STATUS__ = {
    sdkLoaded: false,
    mapCreated: false,
    markerCount: 0,
    clustererCreated: false,
    clusteredMarkerCount: 0,
    mapCreateCount: 0,
    setBoundsCount: 0,
    infoWindowOpenCount: 0,
    ...window.__RTA_KAKAO_MAP_STATUS__,
    ...update
  };
}

function isKakaoSdkReady() {
  const maps = window.kakao?.maps;
  return Boolean(maps?.Map && maps?.Marker && maps?.MarkerClusterer && maps?.LatLng && maps?.InfoWindow);
}

async function loadKakao(): Promise<boolean> {
  const payload = await api.kakaoKey();
  if (!payload.configured || !payload.javascriptKey) {
    updateKakaoStatus({ lastError: "key_missing" });
    return false;
  }
  if (isKakaoSdkReady()) {
    updateKakaoStatus({ sdkLoaded: true, lastError: undefined });
    return true;
  }
  if (!kakaoLoader) {
    kakaoLoader = new Promise<void>((resolve, reject) => {
      document.querySelector(KAKAO_SDK_SCRIPT_SELECTOR)?.remove();
      const script = document.createElement("script");
      script.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(
        payload.javascriptKey
      )}&autoload=false&libraries=clusterer`;
      script.async = true;
      script.dataset.rtaKakaoSdk = "true";
      let settled = false;
      let timeoutId = 0;

      const finish = () => {
        if (settled) return false;
        settled = true;
        window.clearTimeout(timeoutId);
        script.onload = null;
        script.onerror = null;
        return true;
      };

      const fail = (code: string, message: string) => {
        if (!finish()) return;
        script.remove();
        updateKakaoStatus({ sdkLoaded: false, lastError: code });
        reject(new Error(message));
      };

      timeoutId = window.setTimeout(() => {
        fail("sdk_load_timeout", "Kakao Maps JavaScript SDK load timed out");
      }, KAKAO_SDK_TIMEOUT_MS);

      script.onload = () => {
        if (!window.kakao?.maps?.load) {
          fail("sdk_namespace_missing", "Kakao Maps JavaScript SDK loaded without maps namespace");
          return;
        }
        window.kakao.maps.load(() => {
          if (!finish()) return;
          updateKakaoStatus({ sdkLoaded: true, lastError: undefined });
          resolve();
        });
      };
      script.onerror = () => {
        fail("sdk_request_failed", "Kakao Maps JavaScript SDK load failed");
      };
      document.head.appendChild(script);
    }).catch((error) => {
      kakaoLoader = null;
      throw error;
    });
  }
  await kakaoLoader;
  return true;
}

export function KakaoMap({ businesses, selectedId, onSelect, onSearchBounds, searchBusy }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<any>(null);
  const clustererRef = useRef<any>(null);
  const markersRef = useRef<Map<string, any>>(new Map());
  const infoWindowsRef = useRef<Map<string, any>>(new Map());
  const businessByIdRef = useRef<Map<string, BusinessRecord>>(new Map());
  const selectedInfoWindowRef = useRef<any>(null);
  const markerListenersRef = useRef<Array<{ marker: any; type: string; handler: () => void }>>([]);
  const onSelectRef = useRef(onSelect);
  const lastBoundsSignatureRef = useRef<string>("");
  const [state, setState] = useState<"loading" | "ready" | "missing-key" | "empty" | "failed">("loading");
  const [mapVersion, setMapVersion] = useState(0);
  const [loadAttempt, setLoadAttempt] = useState(0);

  const points = useMemo(
    () => businesses.filter((business) => business.latitude != null && business.longitude != null),
    [businesses]
  );
  const pointSignature = useMemo(
    () =>
      points
        .map((item) => `${item.id}:${item.latitude}:${item.longitude}`)
        .sort()
        .join("|"),
    [points]
  );
  const markerSignature = useMemo(
    () =>
      points
        .map((item) =>
          [
            item.id,
            item.latitude,
            item.longitude,
            item.name,
            item.admin_dong_name,
            item.road_address,
            item.lot_address,
            item.matched_keyword,
            item.searched_keyword,
            item.category_small,
            item.category_medium,
            item.phone,
            item.homepage_url,
            item.kakao_place_url,
            item.naver_link_url,
            item.sources.join(",")
          ].join(":")
        )
        .sort()
        .join("|"),
    [points]
  );
  const initialMapPointSignature = points[0] ? `${points[0].id}:${points[0].latitude}:${points[0].longitude}` : "empty";

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  useEffect(() => {
    businessByIdRef.current = new Map(points.map((business) => [business.id, business]));
  }, [points]);

  useEffect(() => {
    let disposed = false;

    async function ensureMap() {
      if (points.length === 0) {
        setState("empty");
        return;
      }
      if (mapRef.current) {
        setState("ready");
        return;
      }
      setState("loading");
      try {
        const loaded = await loadKakao();
        if (!loaded) {
          setState("missing-key");
          return;
        }
        if (disposed || !containerRef.current || !window.kakao?.maps) return;
        const kakao = window.kakao;
        if (!kakao.maps.Map || !kakao.maps.Marker || !kakao.maps.MarkerClusterer) {
          updateKakaoStatus({ lastError: "map_feature_disabled" });
          setState("failed");
          return;
        }
        const first = points[0];
        const map = new kakao.maps.Map(containerRef.current, {
          center: new kakao.maps.LatLng(first.latitude, first.longitude),
          level: 7
        });
        mapRef.current = map;
        updateKakaoStatus({
          mapCreated: true,
          mapCreateCount: (window.__RTA_KAKAO_MAP_STATUS__?.mapCreateCount || 0) + 1,
          ...mapLevelStatus(map)
        });
        clustererRef.current = new kakao.maps.MarkerClusterer({
          map,
          averageCenter: true,
          minLevel: 6
        });
        updateKakaoStatus({ clustererCreated: true });
        setState("ready");
        setMapVersion((value) => value + 1);
      } catch {
        if (disposed) return;
        updateKakaoStatus({
          lastError: window.__RTA_KAKAO_MAP_STATUS__?.lastError || "map_creation_failed"
        });
        setState("failed");
      }
    }

    ensureMap();
    return () => {
      disposed = true;
    };
  }, [initialMapPointSignature, loadAttempt, points]);

  useEffect(() => {
    const map = mapRef.current;
    const kakao = window.kakao;
    if (!map || !kakao?.maps) {
      if (points.length === 0) setState("empty");
      return;
    }

    clearMapObjects();
    if (points.length === 0) {
      lastBoundsSignatureRef.current = "";
      updateKakaoStatus({ markerCount: 0, clusteredMarkerCount: 0 });
      setState("empty");
      return;
    }
    if (!kakao.maps.Marker || !kakao.maps.LatLngBounds || !kakao.maps.InfoWindow) {
      updateKakaoStatus({ lastError: "map_feature_disabled" });
      setState("failed");
      return;
    }

    const clusterer = ensureClusterer(map, kakao);
    if (!clusterer) {
      setState("failed");
      return;
    }

    const bounds = new kakao.maps.LatLngBounds();
    const markers: any[] = [];

    points.forEach((business) => {
      const position = new kakao.maps.LatLng(business.latitude, business.longitude);
      bounds.extend(position);
      const marker = new kakao.maps.Marker({ position, title: business.name });
      const info = new kakao.maps.InfoWindow({ content: buildInfoContent(business) });
      const handler = () => {
        onSelectRef.current(business.id);
        openSelectedBusiness(business.id);
      };

      kakao.maps.event?.addListener?.(marker, "click", handler);
      markerListenersRef.current.push({ marker, type: "click", handler });
      markersRef.current.set(business.id, marker);
      infoWindowsRef.current.set(business.id, info);
      markers.push(marker);
    });

    clusterer.addMarkers?.(markers);
    if (navigator.webdriver) {
      window.__RTA_KAKAO_MAP_TEST__ = {
        triggerMarkerClick
      };
    }
    updateKakaoStatus({ markerCount: markers.length, clusteredMarkerCount: markers.length });
    if (pointSignature && lastBoundsSignatureRef.current !== pointSignature && typeof map.setBounds === "function") {
      map.setBounds(bounds);
      updateKakaoStatus({
        setBoundsCount: (window.__RTA_KAKAO_MAP_STATUS__?.setBoundsCount || 0) + 1,
        ...mapLevelStatus(map)
      });
      lastBoundsSignatureRef.current = pointSignature;
    }
    setState("ready");
  }, [markerSignature, mapVersion]);

  useEffect(() => {
    openSelectedBusiness(selectedId);
  }, [selectedId, markerSignature, mapVersion]);

  useEffect(() => {
    return () => {
      clearMapObjects();
      clustererRef.current = null;
      lastBoundsSignatureRef.current = "";
      mapRef.current = null;
      containerRef.current?.replaceChildren();
    };
  }, []);

  const searchCurrentBounds = () => {
    if (!mapRef.current || !onSearchBounds) return;
    if (typeof mapRef.current.getBounds !== "function") return;
    const bounds = mapRef.current.getBounds();
    const sw = bounds.getSouthWest();
    const ne = bounds.getNorthEast();
    onSearchBounds({
      sw_lat: sw.getLat(),
      sw_lng: sw.getLng(),
      ne_lat: ne.getLat(),
      ne_lng: ne.getLng()
    });
  };

  return (
    <section className="map-panel" aria-label="카카오 지도">
      <div ref={containerRef} className="map-canvas" />
      {onSearchBounds && state === "ready" && (
        <div className="map-actions">
          <button type="button" onClick={searchCurrentBounds} disabled={searchBusy}>
            <Search aria-hidden="true" />
            현재 지도 영역에서 검색
          </button>
        </div>
      )}
      {state !== "ready" && (
        <div className="map-state">
          <MapPin aria-hidden="true" />
          <span>
            {state === "empty" && "현재 필터 조건에 표시할 업체가 없습니다."}
            {state === "missing-key" && "카카오 JavaScript 키가 설정되지 않았습니다."}
            {state === "failed" && "카카오 지도를 불러오지 못했습니다. CDN 허용 설정과 인터넷 연결을 확인해 주세요."}
            {state === "loading" && "지도 생성 중"}
          </span>
          {state === "failed" && (
            <button
              type="button"
              className="map-retry-button"
              onClick={() => {
                updateKakaoStatus({ lastError: undefined });
                setLoadAttempt((value) => value + 1);
              }}
            >
              <RotateCcw aria-hidden="true" />
              지도 다시 불러오기
            </button>
          )}
        </div>
      )}
    </section>
  );

  function ensureClusterer(map: any, kakao: any) {
    if (clustererRef.current) return clustererRef.current;
    if (!kakao.maps.MarkerClusterer) {
      updateKakaoStatus({ lastError: "map_feature_disabled" });
      return null;
    }
    clustererRef.current = new kakao.maps.MarkerClusterer({
      map,
      averageCenter: true,
      minLevel: 6
    });
    updateKakaoStatus({ clustererCreated: true });
    return clustererRef.current;
  }

  function clearMapObjects() {
    selectedInfoWindowRef.current?.close?.();
    selectedInfoWindowRef.current = null;
    const eventApi = window.kakao?.maps?.event;
    markerListenersRef.current.forEach(({ marker, type, handler }) => {
      eventApi?.removeListener?.(marker, type, handler);
    });
    markerListenersRef.current = [];
    const markers = Array.from(markersRef.current.values());
    if (clustererRef.current?.clear) {
      clustererRef.current.clear();
    } else if (clustererRef.current?.removeMarkers && markers.length > 0) {
      clustererRef.current.removeMarkers(markers);
    }
    markers.forEach((marker) => marker.setMap?.(null));
    markersRef.current.clear();
    infoWindowsRef.current.clear();
    delete window.__RTA_KAKAO_MAP_TEST__;
    updateKakaoStatus({ markerCount: 0, clusteredMarkerCount: 0 });
  }

  function triggerMarkerClick(id?: string) {
    const marker = id ? markersRef.current.get(id) : markersRef.current.values().next().value;
    if (!marker) return false;
    const eventApi = window.kakao?.maps?.event;
    if (typeof eventApi?.trigger === "function") {
      eventApi.trigger(marker, "click");
      return true;
    }
    const listener = markerListenersRef.current.find((item) => item.marker === marker && item.type === "click");
    if (!listener) return false;
    listener.handler();
    return true;
  }

  function openSelectedBusiness(id: string | null) {
    if (!id) {
      selectedInfoWindowRef.current?.close?.();
      selectedInfoWindowRef.current = null;
      return;
    }
    const map = mapRef.current;
    const marker = markersRef.current.get(id);
    const info = infoWindowsRef.current.get(id);
    const business = businessByIdRef.current.get(id);
    if (!map || !marker || !info || !business) return;
    if (selectedInfoWindowRef.current && selectedInfoWindowRef.current !== info) {
      selectedInfoWindowRef.current.close?.();
    }
    selectedInfoWindowRef.current = info;
    info.open(map, marker);
    updateKakaoStatus({
      infoWindowOpenCount: (window.__RTA_KAKAO_MAP_STATUS__?.infoWindowOpenCount || 0) + 1,
      ...mapLevelStatus(map)
    });

    const position = createPosition(business);
    if (position && shouldPanToPosition(map, position)) {
      map.panTo?.(position);
      updateKakaoStatus(mapLevelStatus(map));
    }
  }

  function createPosition(business: BusinessRecord) {
    if (business.latitude == null || business.longitude == null || !window.kakao?.maps?.LatLng) return null;
    return new window.kakao.maps.LatLng(business.latitude, business.longitude);
  }
}

function buildInfoContent(business: BusinessRecord) {
  return [
    `<div class="map-info">`,
    `<strong>${escapeHtml(business.name)}</strong>`,
    `<span>${escapeHtml(business.admin_dong_name || "행정동 미확정")}</span>`,
    `<span>${escapeHtml(business.road_address || business.lot_address || "")}</span>`,
    `<span>${escapeHtml(business.matched_keyword || business.searched_keyword || "")}</span>`,
    `<span>${escapeHtml(business.category_small || business.category_medium || "")}</span>`,
    business.phone ? `<span>${escapeHtml(business.phone)}</span>` : "",
    `<span>${escapeHtml(business.sources.map(sourceLabel).join(", "))}</span>`,
    business.homepage_url ? `<a target="_blank" rel="noreferrer" href="${escapeHtml(business.homepage_url)}">홈페이지</a>` : "",
    business.kakao_place_url ? `<a target="_blank" rel="noreferrer" href="${escapeHtml(business.kakao_place_url)}">카카오맵</a>` : "",
    business.naver_link_url ? `<a target="_blank" rel="noreferrer" href="${escapeHtml(business.naver_link_url)}">네이버</a>` : "",
    `</div>`
  ].join("");
}

function shouldPanToPosition(map: any, position: any) {
  if (typeof map.getBounds !== "function") return true;
  const bounds = map.getBounds();
  if (typeof bounds?.contain === "function") return !bounds.contain(position);
  if (typeof bounds?.contains === "function") return !bounds.contains(position);
  return true;
}

function mapLevelStatus(map: any) {
  if (typeof map.getLevel !== "function") return {};
  return { lastLevel: map.getLevel() };
}

function sourceLabel(source: string) {
  const labels: Record<string, string> = {
    SEMAS: "상가정보",
    KAKAO: "카카오",
    NAVER: "네이버",
    MANUAL: "수동"
  };
  return labels[source] || source;
}

function escapeHtml(value: string) {
  return value.replace(/[&<>"']/g, (char) => {
    const map: Record<string, string> = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;"
    };
    return map[char];
  });
}
