# Solr 10.1 CombinedQuerySearchHandler RRF サンプル

Solr 10.1.0 の `CombinedQuerySearchHandler` で、キーワード検索（BM25）とベクトル検索（KNN）の結果を Solr 内で RRF 統合するサンプルです。
情報検索・検索技術 Advent Calendar 2026 の記事「Solrでもハイブリッド検索できるもん！」の検証コードです。

## 必要なもの

- Docker / Docker Compose
- Python 3.10+
- Embeddingモデル `intfloat/multilingual-e5-base`（初回実行時にダウンロードされます）

## 使い方

```bash
docker compose up -d
pip install -r requirements.txt
python scripts/download_data.py --limit 50000  # MIRACL日本語コーパスのサブセット
python scripts/index.py   # コア作成＋文書の投入（data/corpus.jsonl がなければダミー文書）
python scripts/search.py  # キーワード / ベクトル / RRF統合 の結果を比較
```

データセットは MIRACL 日本語コーパス（Wikipedia由来パッセージ約695万件、Apache-2.0）からサブセットを使います。クエリと関連判定（qrels）も公開されているので、BM25単独／ベクトル単独／RRFの精度比較にも使えます。

## ポイント

- 統合検索は `/select` ではなく専用ハンドラ `/search`（`CombinedQuerySearchHandler` + `CombinedQueryComponent`）で実行します。設定は `configset/conf/solrconfig.xml` を参照。
- スタンドアロンモードでは分散検索として実行されるため、`-Dsolr.security.allow.urls=http://localhost:8983/solr/` が必要です（docker-compose.yml に設定済み）。
- RRF の定数 `k` は `combiner.rrf.k` で変更できます（デフォルト60）。
