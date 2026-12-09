"""キーワード検索・ベクトル検索・RRF統合検索を順に実行して比較する。"""
import json
import requests
from common import SOLR, CORE, embed

QUERY_TEXT = "温かい鍋料理が食べたい"
KEYWORD = "鍋"

def show(title, docs):
    print(f"\n== {title} ==")
    for d in docs:
        print(f"  {d['id']}: {d['body']} (score={d.get('score')})")

def main():
    vector = embed([QUERY_TEXT], "query")[0]
    vec_str = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"

    r = requests.get(f"{SOLR}/{CORE}/select", params={
        "q": f"body:{KEYWORD}", "fl": "id,body,score", "rows": 5,
    }, timeout=30); r.raise_for_status()
    show("キーワード検索 (BM25)", r.json()["response"]["docs"])

    r = requests.get(f"{SOLR}/{CORE}/select", params={
        "q": f"{{!knn f=vector topK=5}}{vec_str}", "fl": "id,body,score", "rows": 5,
    }, timeout=30); r.raise_for_status()
    show("ベクトル検索 (KNN)", r.json()["response"]["docs"])

    payload = {
        "queries": {
            "lexical": {"lucene": {"query": f"body:{KEYWORD}"}},
            "vector": f"{{!knn f=vector topK=10}}{vec_str}",
        },
        "limit": 5,
        "fields": "id,body,score",
        "params": {
            "combiner": True,
            "combiner.query": ["lexical", "vector"],
            "combiner.algorithm": "rrf",
            "combiner.rrf.k": 60,
        },
    }
    r = requests.post(f"{SOLR}/{CORE}/search", json=payload, timeout=30); r.raise_for_status()
    show("RRF統合検索 (CombinedQuerySearchHandler)", r.json()["response"]["docs"])

if __name__ == "__main__":
    main()
