# Personal Autonomous Problem Solver (PAPS)

個人専属・自律型問題解決システムの初期実働プロトタイプ。

## Webアプリ（GitHub Pages）

インストール不要でブラウザからそのまま利用できます（データはブラウザの `localStorage` に永続保存、JSONバックアップ／Markdown出力・BYOKでのGemini/OpenAI/Ollama API接続対応）：

👉 **https://swordmaister.github.io/personal-autonomous-problem-solver/**

## ローカルサーバー起動（FastAPI + SQLite版）

```bash
cd /home/antigravity/paps
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

テスト実行（Tests A〜H）：

```bash
cd /home/antigravity/paps
python3 -m unittest discover -s tests -v
```

## アーキテクチャ概要

詳細は [DESIGN.md](./DESIGN.md) を参照してください。

- **4つの中核データ構造** (`app/db.py`, `app/models.py`):
  - `User` & `UserContextItem`（出典・更新日時・確信度・AI推測の承認待ち隔離）
  - `Problem`（自然言語入力・構造化・不変の目的/制約/成功判定基準）
  - `Solution` & `SolutionVersion`（DAG実行グラフ・前提条件・成功率・バージョン管理・ロールバック）
  - `Execution`, `TaskRun`, `VerificationReport`, `PermissionAuditLog`
- **モデル・ハーネス抽象化** (`app/providers.py`, `app/harnesses.py`):
  - ローカル決定論エンジン (`local:deterministic-*-v1`) と外部LLM (`openai`, `gemini`, `anthropic`, `ollama`) を同一インターフェースで切替可能。
  - 未設定の外部LLMは「利用不可」と明示し、架空応答は一切返しません。
  - APIキーは環境変数 (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OLLAMA_BASE_URL`) またはUIからのセッション限定メモリ設定でのみ利用し、ソースコードに埋め込みません。
- **自律実行・独立検証・自動改善** (`app/orchestrator.py`, `app/verifier.py`, `app/planner.py`, `app/matcher.py`):
  - 類似度・前提条件・ユーザー適合度の3軸マッチングによる再利用／新規生成。
  - トポロジカルWaveによる並列実行 (`asyncio.gather`)。
  - 権限ポリシーによる未許可外部操作の事前ブロックと監査ログ記録。
  - 独立検証エージェントによる不変基準評価、不合格時の原因分類・グラフ修正・バージョン保存・再実行。

## 初期プロトタイプにおける未実装・今後の拡張項目

1. **ベクトルDB / グラフDB連携**: 現在はSQLite + 日本語バイグラム/タグのハイブリッド類似度計算 (`SimilarityBackend`) を採用。将来的に pgvector / Qdrant / Neo4j へリポジトリ層と `SimilarityBackend` の差し替えのみで移行可能な設計。
2. **継続的状況監視・予兆検知 (Proactive Monitoring)**: 許可された範囲でのスケジュール監視・イベントトリガーによる先回り問題解決は次フェーズ対象。
3. **実外部アクションコネクタ (Gmail / GitHub / カレンダー等)**: 現在は `ExternalActionGatewayHarness` と `PermissionGuard` により権限境界・承認フロー・監査ログを実装済み。実API送信コネクタは安全なOAuth/承認ワークフローと組み合わせて段階的に追加予定。
4. **LLM-as-a-Judge 検証の拡張**: 外部LLM APIキー設定時に、決定論的チェックに加えて意味的品質評価を併用する拡張余地あり。
