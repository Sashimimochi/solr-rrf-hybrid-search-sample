"""サンプル文書をEmbeddingしてSolrへ投入する。"""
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

def load_docs():
    import json, pathlib
    corpus = pathlib.Path("data/corpus.jsonl")
    if corpus.exists():
        return [(d["id"], d["body"]) for d in map(json.loads, corpus.read_text().splitlines())]
    return DOCS

def main():
    # コア作成（既にあればエラーになるので無視）
    requests.get(f"{SOLR}/admin/cores", params={
        "action": "CREATE", "name": CORE, "configSet": "rrf_sample",
    }, timeout=30)
    docs_src = load_docs()
    vectors = embed([body for _, body in docs_src], "passage")
    docs = [{"id": i, "body": body, "vector": v} for (i, body), v in zip(docs_src, vectors)]
    for start in range(0, len(docs), 1000):
        r = requests.post(f"{SOLR}/{CORE}/update", params={"commit": "true"},
                          json=docs[start:start + 1000], timeout=120)
        r.raise_for_status()
        print(f"indexed {min(start + 1000, len(docs))}/{len(docs)}")
    print(f"indexed {len(docs)} docs")

if __name__ == "__main__":
    main()
