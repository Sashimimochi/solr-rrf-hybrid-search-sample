"""サンプル文書をEmbeddingしてSolrへ投入する。

使い方:
  python scripts/index.py              # data/corpus.jsonl があればそれ、なければダミー8件
  python scripts/index.py --recreate   # コアを作り直してから投入（ダミー→実データ切替時に必須）
  python scripts/index.py --limit 10000  # 先頭N件だけ投入（まず小さく試すとき）
"""
import argparse
import json
import pathlib

import requests
from common import SOLR, CORE, embed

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


def load_docs(limit):
    corpus = pathlib.Path("data/corpus.jsonl")
    if corpus.exists():
        docs = [(d["id"], d["body"]) for d in map(json.loads, corpus.read_text().splitlines())]
    else:
        docs = DOCS
    return docs[:limit] if limit else docs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recreate", action="store_true",
                    help="既存コアを削除して作り直す（ダミー文書の混入を防ぐ）")
    ap.add_argument("--limit", type=int, default=0, help="投入件数の上限（0=全部）")
    args = ap.parse_args()

    if args.recreate:
        requests.get(f"{SOLR}/admin/cores", params={
            "action": "UNLOAD", "core": CORE, "deleteIndex": "true",
            "deleteDataDir": "true", "deleteInstanceDir": "true",
        }, timeout=30)
    r = requests.get(f"{SOLR}/admin/cores", params={
        "action": "CREATE", "name": CORE, "configSet": "rrf_sample",
    }, timeout=30)
    if r.status_code != 200 and not args.recreate:
        print("注意: コア作成に失敗しました（既存コアに追記します）。"
              "ダミーから実データへ切り替える場合は --recreate を付けてください。")

    docs_src = load_docs(args.limit)
    print(f"indexing {len(docs_src)} docs (batch={BATCH})")
    # 全件Embeddingしてから投入すると、5万件では進捗が見えずメモリも食うため
    # バッチごとにEmbedding→投入する
    for start in range(0, len(docs_src), BATCH):
        chunk = docs_src[start:start + BATCH]
        vectors = embed([body for _, body in chunk], "passage")
        docs = [{"id": i, "body": body, "vector": v}
                for (i, body), v in zip(chunk, vectors)]
        r = requests.post(f"{SOLR}/{CORE}/update", params={"commit": "true"},
                          json=docs, timeout=120)
        r.raise_for_status()
        print(f"indexed {min(start + BATCH, len(docs_src))}/{len(docs_src)}", flush=True)
    print(f"indexed {len(docs_src)} docs")


if __name__ == "__main__":
    main()
