# Solr 10.1 CombinedQuerySearchHandler RRF サンプル

Solr 10.1.0 の `CombinedQuerySearchHandler` で、キーワード検索（BM25）とベクトル検索（KNN）の結果を Solr 内で RRF 統合するサンプルです。
情報検索・検索技術 Advent Calendar 2026 の記事「Solrでもハイブリッド検索できるもん！」の検証コードです。

## 必要なもの

- Docker / Docker Compose（Python のローカルインストールは不要。スクリプトもコンテナで実行します）
- Embeddingモデル `intfloat/multilingual-e5-base`（初回実行時にダウンロードされ、Docker ボリュームにキャッシュされます）

## 使い方

```bash
docker compose up -d solr
docker compose build app  # 初回のみ（pip install はイメージの中だけに入ります）
docker compose run --rm app python scripts/index.py   # ダミー8件でまず確認
docker compose run --rm app python scripts/search.py  # キーワード / ベクトル / RRF統合 の結果を比較
docker compose run --rm app python scripts/download_data.py --limit 50000  # MIRACL日本語コーパスのサブセット
docker compose run --rm app python scripts/index.py --recreate --limit 10000
docker compose run --rm app python scripts/search.py
```

`data/` と `results.json` はホスト側の作業ディレクトリに残ります。
ローカルに Python 環境がある場合は従来どおり `pip install -r requirements.txt` して
`python scripts/...` でも実行できます（接続先は環境変数 `SOLR_URL`、未指定時は `http://localhost:8983/solr`）。

データセットは MIRACL 日本語コーパス（Wikipedia由来パッセージ約695万件、Apache-2.0）からサブセットを使います。クエリと関連判定（qrels）も公開されているので、BM25単独／ベクトル単独／RRFの精度比較にも使えます。

## ポイント

- 統合検索は `/select` ではなく専用ハンドラ `/search`（`CombinedQuerySearchHandler` + `CombinedQueryComponent`）で実行します。設定は `configset/conf/solrconfig.xml` を参照。
- スタンドアロンモードでは分散検索として実行されるため、`-Dsolr.security.allow.urls` で自己接続先の許可が必要です（docker-compose.yml にホスト実行用 `localhost` とコンテナ実行用 `solr` の両方を設定済み）。
- RRF の定数 `k` は `combiner.rrf.k` で変更できます（デフォルト60）。
