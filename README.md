# Regional Target Analyzer ｜ 地域別営業ターゲット分析ツール

**公共データを活用した、地域調査・営業計画の業務効率化アプリケーション**

[한국어 안내](docs/README_KO.md) · [公開範囲・データについて](docs/REVIEW_SCOPE.md) · [セキュリティ](SECURITY.md) · [検証結果](docs/VALIDATION.md)

本リポジトリは採用選考・技術レビュー向けに整理した公開版です。元の開発リポジトリからソースコードと再現可能なテストを抽出し、実データ・認証情報・内部記録を含まない構成にしました。画面内のサンプルは架空のデータです。

## 解決したい課題

地域の人口構成や関連事業者を複数のサイトで調査し、手作業で表に整理する作業を効率化するためのツールです。地域の選択から人口・事業者情報の取得、データの照合、地図・一覧での確認、分析結果の出力までを一つの流れにまとめました。

| 機能 | 内容 |
| --- | --- |
| 地域別人口分析 | 公共データAPIを用いた年齢層・性別の集計、欠損・出典の管理 |
| 事業者検索 | 地域・キーワードに基づく検索、ページング、重複統合 |
| 地図・分析画面 | 地域別の比較、事業者リスト、フィルタリング（地図SDKは任意のAPIキーが必要） |
| 保存・出力 | SQLiteへの分析結果保存、Excel・CSV・GeoJSONの出力 |
| 品質管理 | データモード・完全性・出典の区別、単体・統合・UIテスト |

## アーキテクチャ

```mermaid
flowchart LR
  U[利用者] --> F[React / TypeScript]
  F --> A[FastAPI]
  A --> S[分析サービス]
  S --> P[人口データアダプター]
  S --> B[事業者・地図アダプター]
  S --> M[集計・重複統合・出典管理]
  M --> D[(SQLite)]
  D --> E[Excel / CSV / GeoJSON]
  S -. 検証モード .-> T[合成テストデータ]
```

- フロントエンド：React、TypeScript、Vite
- バックエンド：Python 3.12、FastAPI、SQLAlchemy
- データベース：SQLite
- テスト：pytest、Vitest、Playwright（ブラウザ検証用コード）
- 外部サービス：韓国公共データポータル、Kakao Maps。Naver検索は旧比較用アダプターのみで標準設定では無効。

## ローカルで確認する（APIキーなし）

必要環境：Python **3.12**、Node.js **22以上**、npm。第三者APIの認証情報がなくてもサンプル画面とfixtureモードを確認できます。

### 1. バックエンドの依存関係をインストール

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

### 2. フロントエンドをビルド

```bash
cd frontend
npm ci
npm run build
cd ..
```

### 3. ローカルサーバーを起動

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

ブラウザで **http://127.0.0.1:8765/** を開き、設定画面への案内で「샘플 화면 둘러보기」（サンプル画面を見る）を選択します。画面は韓国語です。地図APIキーがない場合はローカル表示となります。

データの収集・集計・保存・出力をAPI経由で確認する場合は以下を実行してください。外部APIへの接続や実データは不要です。

```bash
python scripts/demo_smoke.py
```

## テスト

```bash
python -m pytest
cd frontend
npm test
npm run build
```

テストデータは架空です。地域名と行政コードはパーサーの検証用に残していますが、人口値や事業者名は合成したものです。公開版のfixtureテストの結果は実環境での提供状況や収集件数を保証するものではありません。

## ソースコードの構成

| パス | 内容 |
| --- | --- |
| `backend/app/services/` | 分析・データ照合、保存、出典、重複統合 |
| `backend/app/integrations/` | 公共データ・地図APIアダプター |
| `backend/app/exports/` | Excel・CSV・GeoJSON出力 |
| `frontend/src/features/` | 分析・結果・設定のUI |
| `backend/fixtures/` | 合成データ（実データの保存物ではありません） |
| `backend/tests/` / `frontend/src/` | 単体・統合・コンポーネントテスト |

## 実データを利用する場合

API接続は各データ提供元の利用条件を確認し、利用者自身の認証キーを用意してください。`.env.example` は空の設定項目のみを示したものです。キーはGitに登録しないでください。認証・共有権限を備えた公開Webサービスとしての運用は想定しておらず、**ローカル専用**です。

本版では実際のAPIレスポンスや過去の収集成果物、内部監査記録を除外しています。Windows配布用のビルド設定は参考として同梱していますが、この公開スナップショットのWindowsインストーラーの生成・実機動作は未検証です。

開発・検証には生成AIによる支援も活用しています。公開版は採用選考・技術レビューを目的としており、実データの再配布やサービス提供を許諾するものではありません。
