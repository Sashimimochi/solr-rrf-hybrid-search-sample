# Solr 10.1 CombinedQuerySearchHandler RRF サンプル

Solr 10.1.0 の `CombinedQuerySearchHandler` で、キーワード検索（BM25）とベクトル検索（KNN）の結果を Solr 内で RRF 統合するサンプルです。

詳しい解説と検証結果は、情報検索・検索技術 Advent Calendar 2026 の記事をご覧ください。

[「Solrにもようやくハイブリッド検索が来た！」](https://zenn.dev/sashimimochi/articles/solr-101-rrf-hybrid-search)

## 必要なもの

- Docker / Docker Compose

Python のローカルインストールは不要です。スクリプトもコンテナで実行します。

## 使い方

```bash
docker compose up -d solr1 solr2 ollama
docker compose build app  # 初回のみ
docker compose run --rm app python scripts/index.py   # ダミー8件でまず確認
docker compose run --rm app python scripts/search.py  # キーワード / ベクトル / RRF の結果を比較
```

`index.py` は、configset のアップロード、コレクション `miracl-ja` の作成、Ollama へのモデル pull、モデル登録、文書の投入までをまとめて行います。

実データで試す場合：

```bash
docker compose run --rm app python scripts/download_data.py --limit 50000  # MIRACL日本語コーパス
docker compose run --rm app python scripts/index.py --recreate --limit 10000
docker compose run --rm app python scripts/search.py
```

ダミーから実データへ切り替えるときは `--recreate` が必須です。ダミー文書が残っていると混ざってしまいます。

まっさらな状態からやり直す場合

```bash
docker compose down -v
docker compose up -d solr1 solr2 ollama
```

データセットは [MIRACL 日本語コーパス](https://huggingface.co/datasets/miracl/miracl-corpus)（Wikipedia由来パッセージ約695万件、Apache-2.0）のサブセットを使っています。

## 構成

Solr は **SolrCloud モード**（2ノード＋外部 ZooKeeper）で起動します。コレクションは 2シャード（`numShards=2`、replicationFactor=1）です。

Embedding モデルは [**Bekko Embedding a25m**](https://huggingface.co/hotchpotch/bekko-embedding-v1-a25m)（`hotchpotch/bekko-embedding-v1-a25m:q8_0`、384次元）を、ローカルの **Ollama** で動かします。

## 注意点

- **統合検索（RRF）は専用の `/search` で実行します。** `/search` は `CombinedQuerySearchHandler` です。`/select` は通常の `SearchHandler` のままにしておきます。Solr 10.1.0 では `/select` を `CombinedQuerySearchHandler` にすると、通常クエリが SolrCloud の分散マージで `NullPointerException` になってしまうためです。
- **RRF の定数 `k` は `combiner.rrf.k` で変更できます**（デフォルト60）。
- **統合検索の `numFound` は `numFoundExact=true` のときだけ正確な件数で、それ以外は下限値です。** 深いページングでは `shards.rows` を `start + rows` 以上にしないと、後ろのページの結果が欠けます。
