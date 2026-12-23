import { BookOpen, CheckCircle2, ChevronDown, KeyRound, Link2Off } from "lucide-react";
import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import { api } from "../../api";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { StatusBadge } from "../../components/StatusBadge";
import { TextField } from "../../components/TextField";
import type { SettingsStatus } from "../../types";
import {
  connectionLabel,
  getReadiness,
  isKeyConfigured,
  keyNames,
  publicDataKeys,
  readinessCountText,
  readinessSummary
} from "./readiness";

type SecretInputKey =
  | "public_data"
  | "MOIS_EXACT_AGE_SERVICE_KEY"
  | "MOIS_POPULATION_SERVICE_KEY"
  | "SEMAS_BUSINESS_SERVICE_KEY"
  | "NAVER_CLIENT_ID"
  | "NAVER_CLIENT_SECRET"
  | "KAKAO_JAVASCRIPT_KEY"
  | "KAKAO_REST_API_KEY";

interface SettingsModalProps {
  open: boolean;
  settings: SettingsStatus | null;
  busy: boolean;
  onClose: () => void;
  onSettingsChange: (settings: SettingsStatus) => void;
  onBusyChange: (busy: boolean) => void;
  onToast: (message: string) => void;
  onError: (message: string) => void;
}

const labels: Record<SecretInputKey, string> = {
  public_data: "공공데이터포털 인증키",
  MOIS_EXACT_AGE_SERVICE_KEY: "단일 연령 인구 API 키",
  MOIS_POPULATION_SERVICE_KEY: "통·반 인구 검증 API 키",
  SEMAS_BUSINESS_SERVICE_KEY: "상가정보 API 키",
  NAVER_CLIENT_ID: "Client ID",
  NAVER_CLIENT_SECRET: "Client Secret",
  KAKAO_JAVASCRIPT_KEY: "JavaScript 키(브라우저 공개용)",
  KAKAO_REST_API_KEY: "REST API 키"
};

export function SettingsModal({
  open,
  settings,
  busy,
  onClose,
  onSettingsChange,
  onBusyChange,
  onToast,
  onError
}: SettingsModalProps) {
  const [inputs, setInputs] = useState<Partial<Record<SecretInputKey, string>>>({});
  const [revealed, setRevealed] = useState<Partial<Record<SecretInputKey, boolean>>>({});
  const [advancedPublicData, setAdvancedPublicData] = useState(false);
  const [guide, setGuide] = useState<"public" | "kakao" | "naver" | null>(null);
  const [disconnectKeys, setDisconnectKeys] = useState<string[] | null>(null);

  const readiness = useMemo(() => getReadiness(settings), [settings]);
  const naverDevelopmentEnabled = Boolean(settings?.enable_naver_search);

  const updateInput = (key: SecretInputKey, value: string) => {
    setInputs((prev) => ({ ...prev, [key]: value.replace(/[\r\n]+/g, "") }));
  };

  const paste = async (key: SecretInputKey) => {
    const text = await navigator.clipboard?.readText?.();
    if (text != null) updateInput(key, text.trim());
  };

  const configured = (key: string) => isKeyConfigured(settings, key);
  const dirty = (key: SecretInputKey) => Boolean(inputs[key]?.trim());

  const savePublicData = async () => {
    const unified = inputs.public_data?.trim();
    const payload = advancedPublicData
      ? {
          mois_exact_age_service_key: inputs.MOIS_EXACT_AGE_SERVICE_KEY?.trim() || unified || undefined,
          mois_population_service_key: inputs.MOIS_POPULATION_SERVICE_KEY?.trim() || unified || undefined,
          semas_business_service_key: inputs.SEMAS_BUSINESS_SERVICE_KEY?.trim() || unified || undefined
        }
      : unified
        ? {
            mois_exact_age_service_key: unified,
            mois_population_service_key: unified,
            semas_business_service_key: unified
          }
        : {};
    await saveAndMaybeTest(payload, true, "공공데이터 연결을 확인했어요.");
    setInputs((prev) => ({
      ...prev,
      public_data: "",
      MOIS_EXACT_AGE_SERVICE_KEY: "",
      MOIS_POPULATION_SERVICE_KEY: "",
      SEMAS_BUSINESS_SERVICE_KEY: ""
    }));
  };

  const saveKakao = async () => {
    await saveAndMaybeTest(
      {
        kakao_javascript_key: inputs.KAKAO_JAVASCRIPT_KEY?.trim() || undefined,
        kakao_rest_api_key: inputs.KAKAO_REST_API_KEY?.trim() || undefined
      },
      false,
      "Kakao 연결 정보를 저장했어요."
    );
    setInputs((prev) => ({ ...prev, KAKAO_JAVASCRIPT_KEY: "", KAKAO_REST_API_KEY: "" }));
  };

  const saveNaver = async () => {
    await saveAndMaybeTest(
      {
        naver_client_id: inputs.NAVER_CLIENT_ID?.trim() || undefined,
        naver_client_secret: inputs.NAVER_CLIENT_SECRET?.trim() || undefined
      },
      false,
      "네이버 연결 정보를 저장했어요."
    );
    setInputs((prev) => ({ ...prev, NAVER_CLIENT_ID: "", NAVER_CLIENT_SECRET: "" }));
  };

  const saveAndMaybeTest = async (payload: Record<string, string | undefined>, shouldTest: boolean, message: string) => {
    onBusyChange(true);
    try {
      const cleaned = Object.fromEntries(Object.entries(payload).filter(([, value]) => value));
      const saved = Object.keys(cleaned).length > 0 ? await api.saveSettings(cleaned) : settings;
      const next = shouldTest ? await api.testSettings() : saved;
      if (next) onSettingsChange(next);
      onToast(message);
    } catch (error) {
      onError(error instanceof Error ? error.message : "설정을 저장하지 못했어요.");
    } finally {
      onBusyChange(false);
    }
  };

  const disconnect = async () => {
    if (!disconnectKeys?.length) return;
    onBusyChange(true);
    try {
      let next: SettingsStatus | null = null;
      for (const key of disconnectKeys) {
        next = await api.deleteSetting(key);
      }
      if (next) onSettingsChange(next);
      onToast("연결을 해제했어요.");
      setDisconnectKeys(null);
    } catch (error) {
      onError(error instanceof Error ? error.message : "연결을 해제하지 못했어요.");
    } finally {
      onBusyChange(false);
    }
  };

  return (
    <>
      <Modal open={open} onClose={onClose} title="데이터 연결">
        <div className="settings-layout">
          <section className="settings-summary" aria-label="연결 완료도">
            <div>
              <strong>{readinessSummary(settings)}</strong>
              <span>{readinessCountText(settings)}</span>
            </div>
            <div className="readiness-list">
              {readiness.map((item) => (
                <div key={item.id} className="readiness-item">
                  <span>{item.label}</span>
                  <StatusBadge tone={item.state === "ready" ? "ready" : item.state === "optional" ? "optional" : "attention"}>
                    {item.state === "ready" ? "준비됨" : item.state === "optional" ? "선택 사항" : "확인이 필요해요"}
                  </StatusBadge>
                  <small>{item.description}</small>
                </div>
              ))}
            </div>
          </section>

          <ProviderSection
            title="공공데이터포털"
            description="인구와 상가정보 분석에 함께 사용해요."
            guideLabel="공공데이터 키 발급 방법 보기"
            onGuide={() => setGuide("public")}
          >
            <TextField
              id="public-data-key"
              label={labels.public_data}
              value={inputs.public_data || ""}
              onChange={(value) => updateInput("public_data", value)}
              placeholder={publicDataKeys.every((key) => configured(key)) ? "새 키를 붙여넣어 변경해요" : "일반 인증키를 붙여넣어 주세요"}
              helpText="붙여넣은 키를 인구와 상가정보 연결에 함께 적용해요."
              secret
              configured={publicDataKeys.some((key) => configured(key))}
              dirty={dirty("public_data")}
              revealed={revealed.public_data}
              onToggleReveal={() => setRevealed((prev) => ({ ...prev, public_data: !prev.public_data }))}
              onPasteFromClipboard={() => paste("public_data")}
              onDisconnect={publicDataKeys.some((key) => configured(key)) ? () => setDisconnectKeys(publicDataKeys) : undefined}
              onKeyDown={(event) => {
                if (event.key === "Enter") void savePublicData();
              }}
            />
            <div className="connection-grid">
              <ConnectionLine label="단일 연령 인구" status={settings?.exact_age_api} />
              <ConnectionLine label="통·반 인구" status={settings?.population_api} />
              <ConnectionLine label="상가정보" status={settings?.semas_api} />
            </div>
            <details className="advanced-details" open={advancedPublicData} onToggle={(event) => setAdvancedPublicData(event.currentTarget.open)}>
              <summary>
                <ChevronDown aria-hidden="true" />
                API별로 다른 키 사용하기
              </summary>
              <div className="advanced-grid">
                {publicDataKeys.map((key) => (
                  <TextField
                    key={key}
                    id={key}
                    label={labels[key as SecretInputKey]}
                    value={inputs[key as SecretInputKey] || ""}
                    onChange={(value) => updateInput(key as SecretInputKey, value)}
                    secret
                    configured={configured(key)}
                    dirty={dirty(key as SecretInputKey)}
                    revealed={revealed[key as SecretInputKey]}
                    onToggleReveal={() => setRevealed((prev) => ({ ...prev, [key]: !prev[key as SecretInputKey] }))}
                    onPasteFromClipboard={() => paste(key as SecretInputKey)}
                    onDisconnect={configured(key) ? () => setDisconnectKeys([key]) : undefined}
                  />
                ))}
              </div>
            </details>
            <Button variant="primary" onClick={savePublicData} disabled={busy}>
              저장하고 연결 확인
            </Button>
          </ProviderSection>

          <ProviderSection
            title="Kakao"
            description="JavaScript 키는 브라우저에서 지도를 표시하고 REST 키는 행정동 확인을 보완해요."
            guideLabel="Kakao 키 발급 방법 보기"
            onGuide={() => setGuide("kakao")}
          >
            <TextField
              id="kakao-js"
              label={labels.KAKAO_JAVASCRIPT_KEY}
              value={inputs.KAKAO_JAVASCRIPT_KEY || ""}
              onChange={(value) => updateInput("KAKAO_JAVASCRIPT_KEY", value)}
              secret
              configured={configured(keyNames.kakaoJs)}
              dirty={dirty("KAKAO_JAVASCRIPT_KEY")}
              revealed={revealed.KAKAO_JAVASCRIPT_KEY}
              onToggleReveal={() => setRevealed((prev) => ({ ...prev, KAKAO_JAVASCRIPT_KEY: !prev.KAKAO_JAVASCRIPT_KEY }))}
              onPasteFromClipboard={() => paste("KAKAO_JAVASCRIPT_KEY")}
              onDisconnect={configured(keyNames.kakaoJs) ? () => setDisconnectKeys([keyNames.kakaoJs]) : undefined}
            />
            <TextField
              id="kakao-rest"
              label={labels.KAKAO_REST_API_KEY}
              value={inputs.KAKAO_REST_API_KEY || ""}
              onChange={(value) => updateInput("KAKAO_REST_API_KEY", value)}
              secret
              configured={configured(keyNames.kakaoRest)}
              dirty={dirty("KAKAO_REST_API_KEY")}
              revealed={revealed.KAKAO_REST_API_KEY}
              onToggleReveal={() => setRevealed((prev) => ({ ...prev, KAKAO_REST_API_KEY: !prev.KAKAO_REST_API_KEY }))}
              onPasteFromClipboard={() => paste("KAKAO_REST_API_KEY")}
              onDisconnect={configured(keyNames.kakaoRest) ? () => setDisconnectKeys([keyNames.kakaoRest]) : undefined}
            />
            <p className="helper-copy">등록 권장 도메인: {settings?.kakao_allowed_origin || "http://localhost:8765"}, http://127.0.0.1:8765</p>
            <Button variant="secondary" onClick={saveKakao} disabled={busy}>
              저장
            </Button>
          </ProviderSection>

          {naverDevelopmentEnabled && (
            <ProviderSection
              title="Naver"
              description="기존 데이터 호환과 개발 비교 검증에만 사용해요."
              guideLabel="Naver 개발용 키 발급 방법 보기"
              onGuide={() => setGuide("naver")}
            >
              <TextField
                id="naver-id"
                label={labels.NAVER_CLIENT_ID}
                value={inputs.NAVER_CLIENT_ID || ""}
                onChange={(value) => updateInput("NAVER_CLIENT_ID", value)}
                configured={configured(keyNames.naverId)}
                dirty={dirty("NAVER_CLIENT_ID")}
                onPasteFromClipboard={() => paste("NAVER_CLIENT_ID")}
                onDisconnect={configured(keyNames.naverId) ? () => setDisconnectKeys([keyNames.naverId]) : undefined}
              />
              <TextField
                id="naver-secret"
                label={labels.NAVER_CLIENT_SECRET}
                value={inputs.NAVER_CLIENT_SECRET || ""}
                onChange={(value) => updateInput("NAVER_CLIENT_SECRET", value)}
                secret
                configured={configured(keyNames.naverSecret)}
                dirty={dirty("NAVER_CLIENT_SECRET")}
                revealed={revealed.NAVER_CLIENT_SECRET}
                onToggleReveal={() => setRevealed((prev) => ({ ...prev, NAVER_CLIENT_SECRET: !prev.NAVER_CLIENT_SECRET }))}
                onPasteFromClipboard={() => paste("NAVER_CLIENT_SECRET")}
                onDisconnect={configured(keyNames.naverSecret) ? () => setDisconnectKeys([keyNames.naverSecret]) : undefined}
              />
              <Button variant="secondary" onClick={saveNaver} disabled={busy}>
                저장
              </Button>
            </ProviderSection>
          )}
        </div>
      </Modal>

      <GuideModal guide={guide} onClose={() => setGuide(null)} />
      <Modal open={Boolean(disconnectKeys?.length)} onClose={() => setDisconnectKeys(null)} title="연결을 해제할까요?">
        <div className="confirm-panel">
          <Link2Off aria-hidden="true" />
          <p>저장된 키를 삭제해요. 새 키를 입력하기 전까지 해당 연결은 사용할 수 없어요.</p>
          <div className="modal-actions">
            <Button variant="ghost" onClick={() => setDisconnectKeys(null)}>취소</Button>
            <Button variant="danger" onClick={disconnect} disabled={busy}>삭제</Button>
          </div>
        </div>
      </Modal>
    </>
  );
}

function ProviderSection({
  title,
  description,
  guideLabel,
  onGuide,
  children
}: {
  title: string;
  description: string;
  guideLabel: string;
  onGuide: () => void;
  children: ReactNode;
}) {
  return (
    <section className="provider-card">
      <div className="provider-title">
        <KeyRound aria-hidden="true" />
        <div>
          <h3>{title}</h3>
          <p>{description}</p>
        </div>
      </div>
      <Button variant="ghost" size="small" onClick={onGuide} icon={<BookOpen aria-hidden="true" />}>
        {guideLabel}
      </Button>
      {children}
    </section>
  );
}

function ConnectionLine({ label, status }: { label: string; status?: SettingsStatus["exact_age_api"] }) {
  const ok = status?.connection_status === "ok";
  return (
    <div className="connection-line">
      <span>{label}</span>
      <StatusBadge tone={ok ? "ready" : status?.configured ? "attention" : "missing"}>
        {connectionLabel(status)}
      </StatusBadge>
    </div>
  );
}

function GuideModal({ guide, onClose }: { guide: "public" | "kakao" | "naver" | null; onClose: () => void }) {
  const title = guide === "public" ? "공공데이터포털 키 발급 방법" : guide === "kakao" ? "Kakao 키 발급 방법" : "Naver 키 발급 방법";
  return (
    <Modal open={Boolean(guide)} onClose={onClose} title={title}>
      {guide === "public" && (
        <div className="guide-copy">
          <CheckCircle2 aria-hidden="true" />
          <p>data.go.kr에서 일반 인증키를 복사해요. 단일 연령 인구, 통·반 인구, 상가정보 API는 활용 신청 승인이 각각 필요해요.</p>
          <p>401은 키 문자열 확인, 403은 활용 신청 승인 상태 확인이 먼저예요. 필수 파라미터 오류는 키보다 API 승인 또는 요청 조건을 확인해 주세요.</p>
        </div>
      )}
      {guide === "kakao" && (
        <div className="guide-copy">
          <CheckCircle2 aria-hidden="true" />
          <p>Kakao Developers에서 JavaScript 키와 REST API 키를 확인해요. JavaScript 키는 브라우저 지도 표시, REST 키는 주소와 행정동 확인 보완에 사용해요.</p>
          <p>JavaScript SDK 도메인에는 http://127.0.0.1:8765 와 http://localhost:8765 를 등록해 주세요.</p>
        </div>
      )}
      {guide === "naver" && (
        <div className="guide-copy">
          <CheckCircle2 aria-hidden="true" />
          <p>Naver Developers에서 애플리케이션을 만들고 검색 API를 활성화해요. 이 연결은 `RTA_ENABLE_NAVER_SEARCH=1`인 개발·비교 검증 환경에서만 신규 분석에 사용돼요.</p>
        </div>
      )}
    </Modal>
  );
}
