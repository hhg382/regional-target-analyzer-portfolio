import { ArrowRight, Database, MapPinned } from "lucide-react";
import { Button } from "../../components/Button";

interface OnboardingProps {
  onStart: () => void;
  onSample: () => void;
}

export function Onboarding({ onStart, onSample }: OnboardingProps) {
  return (
    <section className="onboarding" aria-labelledby="onboarding-title">
      <div className="onboarding-copy">
        <span className="eyebrow">Regional Target Analyzer</span>
        <h1 id="onboarding-title">지역별 영업 기회를 찾아볼까요?</h1>
        <p>
          인구와 주변 업체 데이터를 연결하면
          <br />
          읍면동별 영업 타깃을 한눈에 비교할 수 있어요.
        </p>
        <div className="onboarding-actions">
          <Button variant="primary" onClick={onStart} icon={<ArrowRight aria-hidden="true" />}>
            시작하기
          </Button>
          <Button variant="ghost" onClick={onSample}>
            샘플 화면 둘러보기
          </Button>
        </div>
      </div>
      <div className="onboarding-preview" aria-label="샘플 분석 미리보기">
        <div>
          <Database aria-hidden="true" />
          <span>65세 이상 인구</span>
          <strong>24,600</strong>
        </div>
        <div>
          <MapPinned aria-hidden="true" />
          <span>관련 업체</span>
          <strong>2</strong>
        </div>
        <p>가상 데이터로 구성한 샘플입니다. 실제 인구·업체 정보가 아닙니다.</p>
      </div>
    </section>
  );
}
