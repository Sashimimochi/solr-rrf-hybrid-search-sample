# Solr 10.1 CombinedQuerySearchHandler RRF サンプル

Solr 10.1.0 の `CombinedQuerySearchHandler` で、キーワード検索（BM25）とベクトル検索（KNN）の結果を Solr 内で RRF 統合するサンプルです。
情報検索・検索技術 Advent Calendar 2026 の記事「Solrでもハイブリッド検索できるもん！」の検証コードです。

Solr は **SolrCloud モード**（単一ノード＋埋め込み ZooKeeper）で起動します。
Solr 10 から `bin/solr start` のデフォルトが SolrCloud になったため、
`--user-managed` は付けていません。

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

`index.py` が最初にやること:

1. `configset/conf/` を zip 化し、Configsets API
   （`/solr/admin/configs?action=UPLOAD&name=rrf_sample&overwrite=true&cleanup=true`）
   で ZooKeeper へアップロードする
2. Collections API
   （`/solr/admin/collections?action=CREATE&name=idcc&collection.configName=rrf_sample&numShards=1&replicationFactor=1`）
   でコレクション `idcc` を作成する（既にあれば configset を上書きして RELOAD し、追記する）
3. 文書を Embedding して `/solr/idcc/update` へ投入する

以前のスタンドアロン（user-managed）構成や失敗したコレクションが残っている場合は、
一度まっさらにしてから始めてください:

```bash
docker compose down -v
docker compose up -d solr
```

`data/` と `results.json` はホスト側の作業ディレクトリに残ります。
ローカルに Python 環境がある場合は従来どおり `pip install -r requirements.txt` して
`python scripts/...` でも実行できます（接続先は環境変数 `SOLR_URL`、未指定時は `http://localhost:8983/solr`）。

データセットは MIRACL 日本語コーパス（Wikipedia由来パッセージ約695万件、Apache-2.0）からサブセットを使います。クエリと関連判定（qrels）も公開されているので、BM25単独／ベクトル単独／RRFの精度比較にも使えます。

## ポイント

- 統合検索は `/select` ではなく専用ハンドラ `/search`（`CombinedQuerySearchHandler` + `CombinedQueryComponent`）で実行します。設定は `configset/conf/solrconfig.xml` を参照。
- SolrCloud では configset は ZooKeeper 管理です。`configset/` を Solr コンテナにマウントしても使われないので、`index.py` が Configsets API でアップロードします。
- ノード名は `hostname: solr`＋`SOLR_HOST_ADVERTISE=solr` で固定し、クラスタ状態の base_url が `http://solr:8983/solr/` になるようにしています。CombinedQuery の自己接続（分散検索）には `-Dsolr.security.allow.urls` の許可が必要で、docker-compose.yml にホスト実行用 `localhost` とノード間・コンテナ実行用 `solr` の両方を設定済みです。
- RRF の定数 `k` は `combiner.rrf.k` で変更できます（デフォルト60）。
