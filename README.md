# Solr 10.1 CombinedQuerySearchHandler RRF サンプル

Solr 10.1.0 の `CombinedQuerySearchHandler` で、キーワード検索（BM25）とベクトル検索（KNN）の結果を Solr 内で RRF 統合するサンプルです。
情報検索・検索技術 Advent Calendar 2026 の記事「Solrにもようやくハイブリッド検索が来た！」の検証コードです。

Solr は **SolrCloud モード**（2ノード＋外部 ZooKeeper）で起動します。
Solr 10 から `bin/solr start` のデフォルトが SolrCloud になったため、
`--user-managed` は付けていません。コレクションは 2シャード
（`numShards=2`、replicationFactor=1）で、シャードごとに1つの
レプリカがノードに1つずつ載ります。

## Embedding は Solr がやる（Python の Embedding コードなし）

ベクトル化は Python では行いません。Solr 9.9 で追加された
`TextToVectorUpdateProcessorFactory` が、インデックス時に Solr 内から
Embedding API を叩いて文書をベクトル化します。
Solr 9.8 ではクエリ時（`knn_text_to_vector`）だけだったのが、9.9 で
インデックス時にも対応した、というのがこの機能のポイントです。

Embedding モデルは **Bekko Embedding a25m**
（`hotchpotch/bekko-embedding-v1-a25m:q8_0`、384次元、L2正規化済み、
多言語、MIT、query/passage の prefix 不要）を、ローカルの **Ollama** で動かします。
Solr 自体がモデルを動かすわけではなく、Ollama の OpenAI 互換 API
（`POST /v1/embeddings`）を LangChain4j 経由で叩きます。

> ⚠️ Ollama 経由は公式対応ではありません。Solr が公式に挙げている
> Text-to-Vector のモデルは Hugging Face / MistralAI / OpenAI / Cohere の
> 4種のみで、Ollama は含まれていません。このサンプルは
> `OpenAiEmbeddingModel` の `baseUrl` を Ollama に向ける非公式の迂回策で、
> **実機での動作は未検証**です。まずダミー8件で試してください。

- CPU 用のタグは `q8_0` です。GPU / Apple Silicon の場合はデフォルトの
  BF16 タグ（`hotchpotch/bekko-embedding-v1-a25m`）を使ってください。
- Docker 内から Ollama を指すホスト名は `ollama` です
  （`models/bekko-ollama.json` の `baseUrl` を参照）。
  Docker を使わずローカルの Solr で動かす場合は
  `http://localhost:11434/v1` に読み替えてください。

## 必要なもの

- Docker / Docker Compose（Python のローカルインストールは不要。スクリプトもコンテナで実行します）
- Embeddingモデルは Ollama が `docker compose up -d ollama` で起動し、
  `index.py` が自動で pull します（初回のみダウンロードされます）

## 使い方

```bash
docker compose up -d solr1 solr2 ollama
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
   （`/solr/admin/collections?action=CREATE&name=miracl-ja&collection.configName=rrf_sample&numShards=2&replicationFactor=1`）
   でコレクション `miracl-ja` を作成する（既にあれば configset を上書きして RELOAD し、追記する）
3. Ollama に Bekko Embedding モデルを pull する（`POST /api/pull`）
4. `models/bekko-ollama.json` を text-to-vector-model-store へ登録する
   （`PUT /solr/miracl-ja/schema/text-to-vector-model-store`）。
   モデルストアはノードごとに持つため、CLUSTERSTATUS で拾った
   全ノード（solr1・solr2）へ登録する。登録済みのノードは
   400 "already exists" になるので、そのまま続行する
5. 文書を **id/body のみ**で `/solr/miracl-ja/update?commit=true&update.chain=textToVector`
   へ投入する。ベクトルは Solr 側の `TextToVectorUpdateProcessorFactory` が付ける

以前のスタンドアロン（user-managed）構成や失敗したコレクションが残っている場合は、
一度まっさらにしてから始めてください:

```bash
docker compose down -v
docker compose up -d solr1 solr2 ollama
```

`data/` と `results.json` はホスト側の作業ディレクトリに残ります。
ローカルに Python 環境がある場合は従来どおり `pip install -r requirements.txt` して
`python scripts/...` でも実行できます（接続先は環境変数 `SOLR_URL`、未指定時は `http://localhost:8983/solr`。
Ollama の接続先は環境変数 `OLLAMA_URL`、未指定時は `http://localhost:11434`）。

データセットは MIRACL 日本語コーパス（Wikipedia由来パッセージ約695万件、Apache-2.0）からサブセットを使います。クエリと関連判定（qrels）も公開されているので、BM25単独／ベクトル単独／RRFの精度比較にも使えます。

## ポイント

- 統合検索（RRF）は専用の `/search` で実行します。`/search` は `CombinedQuerySearchHandler`（+ `CombinedQueryComponent`）です。`/select` は通常の `SearchHandler` のままにしておきます。Solr 10.1.0 では `/select` を `CombinedQuerySearchHandler` にすると、通常クエリ（`combiner` なし）が SolrCloud の分散マージ（`CombinedQueryComponent.mergeIds`）で `NullPointerException` になってしまうためです。設定は `configset/conf/solrconfig.xml` を参照。
- SolrCloud では configset は ZooKeeper 管理です。`configset/` を Solr コンテナにマウントしても使われないので、`index.py` が Configsets API でアップロードします。
- ノード名は `hostname: solr1`／`solr2`＋`SOLR_HOST_ADVERTISE=solr1`／`solr2` で固定し、クラスタ状態の base_url が `http://solr1:8983/solr/`・`http://solr2:8983/solr/` になるようにしています。2ノードではノード同士が広告ホストでシャード問い合わせをし合うため、ここがほんとうに効いてきます。広告ホストがコンテナID（起動ごとに変わる）だと、共有 ZooKeeper に古いノード情報が残ってしまいます。SolrCloud ではシャード URL はクラスタ状態（ZooKeeper）から自動で許可されるため、`-Dsolr.security.allow.urls` の指定は不要です（スタンドアロン時代の名残だったので削除しました）。
- RRF の定数 `k` は `combiner.rrf.k` で変更できます（デフォルト60）。
- `textToVector` チェーンはデフォルトにはしていません。`index.py` が
  `update.chain=textToVector` で明示的に指定します。
- `knn_text_to_vector` クエリパーサの宣言は、text-to-vector-model-store の
  初期化に必須です。宣言がないとモデル登録が失敗します。
- 以前は Python（sentence-transformers）で `intfloat/multilingual-e5-base`
  （768次元）を Embedding していましたが、この変更で torch / sentence-transformers
  が不要になり、app イメージが小さく・ビルドも速くなりました。
  ベクトル次元は 384 に変わっています（`configset/conf/managed-schema.xml`）。

## 実運用のハマりポイント（この構成で体験できるもの）

- **ZooKeeper は共有する。** ノードごとに埋め込み ZooKeeper を使うと、ノードごとに別々のクラスタになって互いを認識しません。このサンプルでは `zk` サービスを1つ立て、両ノードから `ZK_HOST=zk:2181` でつないでいます。
- **広告ホストは固定する。** `SOLR_HOST_ADVERTISE` がないと、ノードはコンテナIDを広告します。起動ごとに変わるうえ、共有 ZooKeeper に古いノード情報が残ります。2ノードではノード同士のシャード問い合わせが広告ホスト経由になるため、ここがほんとうに効いてきます。
- **replicationFactor=1 だとノード障害で部分結果になる。** このサンプルは各シャードのレプリカが1つだけなので、ノードが1つ落ちるとそのシャードは検索不能になります。実運用では replicationFactor=2 以上にしてください。
- **`/select` を統合検索用ハンドラにしない。** Solr 10.1.0 の `CombinedQueryComponent.mergeIds` は、分散検索のマージ時に `combiner.query` パラメータを前提としており、通常クエリ（`combiner` なし）だと `NullPointerException`（`queriesToCombineKeys is null`）で 500 になります。`prepare`/`process` は通常クエリを素通しするので一見共存できそうですが、SolrCloud の分散マージで壊れます。統合検索は専用の `/search` ハンドラに分け、`/select` は通常の `SearchHandler` のままにしてください。なお、この挙動は執筆時点の main ブランチでも直っていません。
- **モデルストアはノードごとに持つ。** `text-to-vector-model-store` は ZooKeeper 共有ではないため、solr1 だけにモデルを登録しても solr2 からは見えません。インデックスは通ります（更新チェーンはリクエストを受けた solr1 で動くため、shard2 行きの文書にもベクトルが付きます）が、分散検索では shard2 のレプリカを持つ solr2 でもクエリをベクトル化する必要があり、そちらにモデルが無いと KNN が 400 `The model requested 'bekko-ollama' can't be found in the store` になります。`index.py` は CLUSTERSTATUS で全ノードを拾って登録するので、初回からこの問題は起きません。手動で登録する場合は solr1（8983番）と solr2（8984番）の両方へ PUT してください。
- **シャードをまたぐと `numFound` と `shards.rows` が効いてくる。** 統合検索の `numFound` は `numFoundExact=true` のときだけ正確な件数で、それ以外は下限値です。深いページングでは `shards.rows` を `start + rows` 以上にしないと、後ろのページの結果が欠けます。
