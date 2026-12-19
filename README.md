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

まっさらな状態からやり直す場合：

```bash
docker compose down -v
docker compose up -d solr1 solr2 ollama
```

ローカルに Python 環境がある場合は、`pip install -r requirements.txt` して `python scripts/...` でも実行できます。接続先は環境変数 `SOLR_URL`（未指定時は `http://localhost:8983/solr`）、Ollama の接続先は `OLLAMA_URL`（未指定時は `http://localhost:11434`）です。

データセットは MIRACL 日本語コーパス（Wikipedia由来パッセージ約695万件、Apache-2.0）のサブセットです。クエリと関連判定（qrels）も公開されているので、BM25単独／ベクトル単独／RRFの精度比較にも使えます。

## 構成

Solr は **SolrCloud モード**（2ノード＋外部 ZooKeeper）で起動します。コレクションは 2シャード（`numShards=2`、replicationFactor=1）です。

Embedding は Python では行いません。Solr 9.9 で追加された `TextToVectorUpdateProcessorFactory` が、インデックス時に Solr 内から Embedding API を叩いて文書をベクトル化します。

Embedding モデルは **Bekko Embedding a25m**（`hotchpotch/bekko-embedding-v1-a25m:q8_0`、384次元）を、ローカルの **Ollama** で動かします。Solr 自体がモデルを動かすわけではなく、Ollama の OpenAI 互換 API（`POST /v1/embeddings`）を LangChain4j 経由で叩きます。

> ⚠️ Ollama 経由は公式対応ではありません。Solr が公式に挙げている Text-to-Vector のモデルは Hugging Face / MistralAI / OpenAI / Cohere の 4種のみで、Ollama は含まれていません。このサンプルは `OpenAiEmbeddingModel` の `baseUrl` を Ollama に向ける非公式の迂回策です。

CPU 用のタグは `q8_0` です。GPU / Apple Silicon の場合はデフォルトの BF16 タグ（`hotchpotch/bekko-embedding-v1-a25m`）を使ってください。

Docker 内から Ollama を指すホスト名は `ollama` です（`models/bekko-ollama.json` の `baseUrl` を参照）。Docker を使わずローカルの Solr で動かす場合は `http://localhost:11434/v1` に読み替えてください。

## 注意点

- **統合検索（RRF）は専用の `/search` で実行します。** `/search` は `CombinedQuerySearchHandler` です。`/select` は通常の `SearchHandler` のままにしておきます。Solr 10.1.0 では `/select` を `CombinedQuerySearchHandler` にすると、通常クエリが SolrCloud の分散マージで `NullPointerException` になってしまうためです。
- **モデルは両ノードへ登録します。** `text-to-vector-model-store` はノードごとに持つ（ZooKeeper 共有ではない）ため、solr1 だけに登録しても solr2 からは見えず、分散検索で KNN が 400 になります。`index.py` は solr1・solr2 の両方へ決め打ちで登録します。片方でも失敗したらその場で止めます。
- **RRF の定数 `k` は `combiner.rrf.k` で変更できます**（デフォルト60）。
- **統合検索の `numFound` は `numFoundExact=true` のときだけ正確な件数で、それ以外は下限値です。** 深いページングでは `shards.rows` を `start + rows` 以上にしないと、後ろのページの結果が欠けます。
