import type { AnalysisResult } from "./types";

export type DesktopExportKind = "excel" | "geojson" | "csvZip";

export type DesktopSaveResult =
  | {
      status: "saved";
      filename: string;
      path: string;
      directory: string;
    }
  | { status: "cancelled" }
  | { status: "error"; message?: string };

export type DesktopOpenResult =
  | { status: "opened" }
  | { status: "error"; message?: string };

export interface SaveExportResult {
  result: DesktopSaveResult;
  native: boolean;
}

interface DesktopApi {
  save_excel_as?: (runId: string) => Promise<DesktopSaveResult>;
  save_geojson_as?: (runId: string) => Promise<DesktopSaveResult>;
  save_csv_zip_as?: (runId: string) => Promise<DesktopSaveResult>;
  open_last_export_file?: () => Promise<DesktopOpenResult>;
  open_last_export_directory?: () => Promise<DesktopOpenResult>;
}

declare global {
  interface Window {
    pywebview?: {
      api?: DesktopApi;
    };
  }
}

export function hasDesktopBridge() {
  return Boolean(window.pywebview?.api);
}

export function shouldWaitForDesktopBridge() {
  return !isDevelopmentBrowser() && !hasDesktopBridge();
}

export async function saveExport(result: AnalysisResult, kind: DesktopExportKind): Promise<SaveExportResult> {
  const bridge = getDesktopSaveMethod(kind);
  if (bridge) {
    return { result: await bridge(result.run_id), native: true };
  }

  if (shouldWaitForDesktopBridge()) {
    const readyBridge = await waitForDesktopSaveMethod(kind);
    if (readyBridge) {
      return { result: await readyBridge(result.run_id), native: true };
    }
    return {
      native: true,
      result: {
        status: "error",
        message: "데스크톱 저장 기능이 아직 준비되지 않았어요."
      }
    };
  }

  return { result: await downloadExportInBrowser(result, kind), native: false };
}

export async function openLastExportFile() {
  return window.pywebview?.api?.open_last_export_file?.() ?? unsupportedOpenResult();
}

export async function openLastExportDirectory() {
  return window.pywebview?.api?.open_last_export_directory?.() ?? unsupportedOpenResult();
}

async function waitForDesktopSaveMethod(kind: DesktopExportKind) {
  return new Promise<((runId: string) => Promise<DesktopSaveResult>) | null>((resolve) => {
    const existing = getDesktopSaveMethod(kind);
    if (existing) {
      resolve(existing);
      return;
    }

    const timeout = window.setTimeout(() => {
      window.removeEventListener("pywebviewready", onReady);
      resolve(getDesktopSaveMethod(kind));
    }, 1500);

    function onReady() {
      window.clearTimeout(timeout);
      window.removeEventListener("pywebviewready", onReady);
      resolve(getDesktopSaveMethod(kind));
    }

    window.addEventListener("pywebviewready", onReady, { once: true });
  });
}

function getDesktopSaveMethod(kind: DesktopExportKind) {
  const api = window.pywebview?.api;
  if (kind === "excel") return api?.save_excel_as ?? null;
  if (kind === "geojson") return api?.save_geojson_as ?? null;
  return api?.save_csv_zip_as ?? null;
}

async function downloadExportInBrowser(result: AnalysisResult, kind: DesktopExportKind): Promise<DesktopSaveResult> {
  const response = await fetch(exportUrl(result.run_id, kind));
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `HTTP ${response.status}`);
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  const filename = defaultExportFilename(result, kind);
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
  return { status: "saved", filename, path: "", directory: "" };
}

function exportUrl(runId: string, kind: DesktopExportKind) {
  const encodedRunId = encodeURIComponent(runId);
  if (kind === "excel") return `/api/analysis/${encodedRunId}/export/excel`;
  if (kind === "geojson") return `/api/analysis/${encodedRunId}/export/geojson`;
  return `/api/analysis/${encodedRunId}/export/csv.zip`;
}

export function defaultExportFilename(result: AnalysisResult, kind: DesktopExportKind) {
  const label =
    kind === "geojson" ? "업체지도" : kind === "csvZip" ? "영업타깃분석_CSV" : "영업타깃분석";
  const extension = kind === "geojson" ? ".geojson" : kind === "csvZip" ? ".zip" : ".xlsx";
  return `${safeFilename(`${result.request.sido}_${result.request.sigungu}_${label}_${result.run_id}`)}${extension}`;
}

function safeFilename(value: string) {
  const normalized = value.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "").replace(/\s+/g, "_").replace(/^[ ._]+|[ ._]+$/g, "");
  return (normalized || "export").slice(0, 150).replace(/[ ._]+$/g, "") || "export";
}

function isDevelopmentBrowser() {
  return import.meta.env.DEV || window.location.port === "5174";
}

function unsupportedOpenResult(): Promise<DesktopOpenResult> {
  return Promise.resolve({
    status: "error",
    message: "현재 운영체제에서는 자동으로 열 수 없어요."
  });
}
