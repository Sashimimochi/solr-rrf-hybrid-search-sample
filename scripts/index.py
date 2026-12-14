"""サンプル文書をSolrへ投入する。

Embedding は Python では行わない。
TextToVectorUpdateProcessorFactory が、インデックス時に Solr 内から
ローカル Ollama（Bekko Embedding）の OpenAI 互換 API を叩いて
body をベクトル化し、vector フィールドへ入れる。
そのため投入する文書は id/title/body で、update.chain=textToVector を指定する。

SolrCloud 前提: configset/conf/ を Configsets API で ZooKeeper へ
アップロードし、Collections API でコレクションを作成してから投入する。
構成は 2ノード＋外部 ZooKeeper（docker-compose.yml 参照）で、
コレクションは 2シャード（numShards=2、replicationFactor=1）。
各シャードのレプリカは1つずつ、ノードに1つずつ載る。

使い方:
  python scripts/index.py              # data/corpus.jsonl があればそれ、なければダミー8件
  python scripts/index.py --recreate   # コレクションを作り直してから投入（ダミー→実データ切替時に必須）
  python scripts/index.py --limit 10000  # 先頭N件だけ投入（まず小さく試すとき）
"""
import argparse
import io
import json
import pathlib
import time
import zipfile

import requests
from common import SOLR, CORE, OLLAMA_URL, MODEL_NAME, MODEL_STORE_NAME

CONFIGSET = "rrf_sample"
# scripts/ の親（リポジトリ直下）にある configset/conf/ を使う。
# app コンテナでは .:/app マウント、ローカル実行でも同じ相対位置になる
CONF_DIR = pathlib.Path(__file__).resolve().parent.parent / "configset" / "conf"
MODEL_FILE = pathlib.Path(__file__).resolve().parent.parent / "models" / "bekko-ollama.json"

DOCS = [
    ("1", "熱々のおいしい鍋を家族でつつきながら食べるのは、一番の幸せだ。"),
    ("2", "冬、といえば鍋だ。"),
    ("3", "冬になり、寒くなるにつれて、煮込む系の料理がしたくなる。"),
    ("4", "おいしく楽しく料理をしてみてはいかがでしょうか。"),
    ("5", "［グルメ］鍋"),
    ("6", "夏は冷たいそうめんが食べたくなる。"),
    ("7", "新しいスマートフォンが発売された。"),
    ("8", "味噌汁と焼き魚の朝ごはんは落ち着く。"),
]

BATCH = 500

# CLUSTERSTATUS 取得・モデル登録 PUT のリトライ回数と間隔（秒）。
# Solr 起動直後など一時的な失敗で solr1 だけに登録されるのを防ぐ。
CLUSTERSTATUS_RETRIES = 3
MODEL_PUT_RETRIES = 3
RETRY_INTERVAL = 1


def load_docs(limit):
    corpus = pathlib.Path("data/corpus.jsonl")
    if corpus.exists():
        docs = [(d["id"], d["title"], d["body"])
                for d in map(json.loads, corpus.read_text().splitlines())]
    else:
        docs = [(i, "", body) for i, body in DOCS]
    return docs[:limit] if limit else docs


def collections():
    """コレクション一覧を返す。Solr 未起動なら None（起動待ち用）。"""
    try:
        r = requests.get(f"{SOLR}/admin/collections",
                         params={"action": "LIST"}, timeout=10)
    except requests.ConnectionError:
        return None
    if r.status_code != 200:
        return None
    return r.json().get("collections", [])


def wait_solr():
    for _ in range(60):
        cols = collections()
        if cols is not None:
            return cols
        time.sleep(1)
    raise SystemExit(
        "Solr に接続できませんでした。`docker compose up -d solr1 solr2` で起動しているか、"
        "`docker compose logs solr1 solr2` のエラーを確認してください。"
    )


def upload_configset():
    """configset/conf/ を zip 化して ZooKeeper へアップロードする。

    zip は conf/ の中身がトップレベルに来る形（solrconfig.xml が直下）。
    overwrite+cleanup で、既存 configset も常にリポジトリの内容に揃える。
    """
    if not (CONF_DIR / "solrconfig.xml").exists():
        raise SystemExit(f"configset が見つかりません: {CONF_DIR}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(CONF_DIR.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(CONF_DIR))
    r = requests.post(
        f"{SOLR}/admin/configs",
        params={"action": "UPLOAD", "name": CONFIGSET,
                "overwrite": "true", "cleanup": "true"},
        data=buf.getvalue(),
        headers={"Content-Type": "application/octet-stream"},
        timeout=60,
    )
    if r.status_code != 200:
        raise SystemExit(
            f"configset '{CONFIGSET}' のアップロードに失敗しました"
            f"（HTTP {r.status_code} {r.text[:1000]}）。\n"
            "Solr が SolrCloud モードで起動しているか"
            "（--user-managed を付けていないか）確認してください。"
        )
    print(f"configset '{CONFIGSET}' を ZooKeeper へアップロードしました")


def collection_ready():
    """コレクションが検索可能な状態か（レプリカ active）を CLUSTERSTATUS で確認。"""
    try:
        r = requests.get(f"{SOLR}/admin/collections", params={
            "action": "CLUSTERSTATUS", "collection": CORE,
        }, timeout=10)
    except requests.ConnectionError:
        return False
    if r.status_code != 200:
        return False
    shards = (r.json().get("cluster", {}).get("collections", {})
              .get(CORE, {}).get("shards", {}))
    replicas = [rep for shard in shards.values()
                for rep in shard.get("replicas", {}).values()]
    return bool(replicas) and all(rep.get("state") == "active" for rep in replicas)


def ensure_collection(recreate):
    """コレクションが無い状態で /update を叩くと 404 になるだけなので、
    作成失敗はここで原因を表示して止める。"""
    cols = wait_solr()

    if recreate and CORE in cols:
        r = requests.get(f"{SOLR}/admin/collections", params={
            "action": "DELETE", "name": CORE,
        }, timeout=60)
        if r.status_code != 200:
            raise SystemExit(
                f"コレクション '{CORE}' の削除に失敗しました"
                f"（HTTP {r.status_code} {r.text[:1000]}）。"
            )
        cols = wait_solr()

    upload_configset()

    if CORE in cols:
        # configset を上書きしたので、既存コレクションへ反映するため RELOAD する
        r = requests.get(f"{SOLR}/admin/collections", params={
            "action": "RELOAD", "name": CORE,
        }, timeout=60)
        if r.status_code != 200:
            raise SystemExit(
                f"コレクション '{CORE}' の RELOAD に失敗しました"
                f"（HTTP {r.status_code} {r.text[:1000]}）。\n"
                "configset/conf/ の内容（solrconfig.xml・managed-schema.xml・"
                "lang/stoptags_ja.txt）を確認してください。"
            )
        print(f"collection '{CORE}' は既にあるので、そのまま追記します"
              "（作り直す場合は --recreate）")
    else:
        r = requests.get(f"{SOLR}/admin/collections", params={
            "action": "CREATE", "name": CORE,
            "collection.configName": CONFIGSET,
            # 2シャード・replicationFactor=1。ノードが1つ落ちると
            # そのシャードは検索不能になる（実運用では 2 以上にする）。
            "numShards": 2, "replicationFactor": 1,
        }, timeout=120)
        # CREATE は HTTP 200 でも failure を含むことがある
        if r.status_code != 200 or "failure" in r.text:
            raise SystemExit(
                f"コレクション '{CORE}' を作成できませんでした"
                f"（HTTP {r.status_code} {r.text[:1000]}）。\n"
                "`docker compose logs solr1 solr2` のエラーと、古い失敗コレクションが"
                "残っていないか（その場合は --recreate、または "
                "`docker compose down -v` で作り直し）を確認してください。"
            )
        print(f"collection '{CORE}' を作成しました（configset={CONFIGSET}）")

    for _ in range(120):
        if collection_ready():
            return
        time.sleep(1)
    raise SystemExit(
        f"コレクション '{CORE}' が active になりませんでした。"
        "`docker compose logs solr1 solr2` を確認してください。"
    )


def pull_ollama_model():
    """Ollama に Bekko Embedding モデルを pull する。

    /api/pull は NDJSON をストリーミングで返す。status=success の行が
    来るまで読み、error があればそこで止める。
    """
    try:
        r = requests.post(f"{OLLAMA_URL}/api/pull", json={"name": MODEL_NAME},
                          stream=True, timeout=600)
    except requests.ConnectionError:
        raise SystemExit(
            f"Ollama に接続できませんでした（{OLLAMA_URL}）。"
            "`docker compose up -d ollama` で起動しているか確認してください。"
        )
    if r.status_code != 200:
        raise SystemExit(
            f"Ollama へのモデル pull に失敗しました"
            f"（HTTP {r.status_code} {r.text[:1000]}）。"
        )
    for line in r.iter_lines(decode_unicode=True):
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("error"):
            raise SystemExit(
                f"Ollama へのモデル pull に失敗しました: {row['error']}"
            )
        if row.get("status"):
            print(f"ollama pull: {row['status']}", flush=True)
        if row.get("status") == "success":
            print(f"Ollama モデル '{MODEL_NAME}' の準備ができました")
            return
    raise SystemExit(
        f"Ollama へのモデル pull が success にならずに終わりました"
        f"（{MODEL_NAME}）。`docker compose logs ollama` を確認してください。"
    )


def live_nodes():
    """コレクションのレプリカが載っている全ノードの baseUrl を返す。

    CLUSTERSTATUS からレプリカの baseUrl（例: http://solr1:8983/solr）を
    集める。取れなければ警告を出して SOLR（solr1）だけにフォールバックする。
    """
    for _ in range(CLUSTERSTATUS_RETRIES):
        try:
            r = requests.get(f"{SOLR}/admin/collections", params={
                "action": "CLUSTERSTATUS", "collection": CORE,
            }, timeout=10)
        except requests.RequestException:
            r = None
        if r is not None and r.status_code == 200:
            shards = (r.json().get("cluster", {}).get("collections", {})
                      .get(CORE, {}).get("shards", {}))
            nodes = []
            for shard in shards.values():
                for rep in shard.get("replicas", {}).values():
                    url = rep.get("baseUrl", "").rstrip("/")
                    if url and url not in nodes:
                        nodes.append(url)
            if nodes:
                return nodes
        time.sleep(RETRY_INTERVAL)
    print("警告: CLUSTERSTATUS からノード一覧が取れなかったため、"
          f"{SOLR}（solr1）のみにモデルを登録します")
    return [SOLR]


def upload_model():
    """models/bekko-ollama.json を text-to-vector-model-store へ登録する。

    モデルストアはノードごとに持つ（ZooKeeper 共有ではない）ため、
    CLUSTERSTATUS で拾った全ノードへ登録する。
    登録済みのノードは 400 "already exists" になるので成功扱いにする。
    """
    if not MODEL_FILE.exists():
        raise SystemExit(f"モデル定義が見つかりません: {MODEL_FILE}")
    payload = MODEL_FILE.read_bytes()
    for node in live_nodes():
        for attempt in range(MODEL_PUT_RETRIES):
            try:
                r = requests.put(
                    f"{node}/{CORE}/schema/text-to-vector-model-store",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=30,
                )
            except requests.RequestException:
                r = None
            if r is not None and r.status_code == 200:
                print(f"モデル '{MODEL_STORE_NAME}' を {node} の "
                      f"text-to-vector-model-store へ登録しました")
                break
            if r is not None and r.status_code == 400 and "already exists" in r.text:
                print(f"モデル '{MODEL_STORE_NAME}' は {node} に登録済みです")
                break
            if attempt + 1 < MODEL_PUT_RETRIES:
                time.sleep(RETRY_INTERVAL)
                continue
            detail = (f"（HTTP {r.status_code} {r.text[:1000]}）"
                      if r is not None else "（接続できませんでした）")
            raise SystemExit(
                f"モデル '{MODEL_STORE_NAME}' の {node} への登録に失敗しました"
                f"{detail}。"
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recreate", action="store_true",
                    help="既存コレクションを削除して作り直す（ダミー文書の混入を防ぐ）")
    ap.add_argument("--limit", type=int, default=0, help="投入件数の上限（0=全部）")
    args = ap.parse_args()

    ensure_collection(args.recreate)
    pull_ollama_model()
    upload_model()

    docs_src = load_docs(args.limit)
    print(f"indexing {len(docs_src)} docs (batch={BATCH})")
    # ベクトルは Solr 側の TextToVectorUpdateProcessorFactory が付けるため、
    # ここでは id/title/body を送り、update.chain=textToVector を指定する
    for start in range(0, len(docs_src), BATCH):
        chunk = docs_src[start:start + BATCH]
        docs = [{"id": i, "title": title, "body": body}
                for i, title, body in chunk]
        r = requests.post(f"{SOLR}/{CORE}/update",
                          params={"commit": "true", "update.chain": "textToVector"},
                          json=docs, timeout=120)
        r.raise_for_status()
        print(f"indexed {min(start + BATCH, len(docs_src))}/{len(docs_src)}", flush=True)
    print(f"indexed {len(docs_src)} docs")


if __name__ == "__main__":
    main()
