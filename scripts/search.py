"""キーワード検索・ベクトル検索・RRF統合検索（k=60 / k=10）を順に実行して比較する。

記事のTODO差し替えに必要な numFound / numFoundExact も表示し、
結果一式を results.json に保存する（そのまま記事へ貼れる形）。
"""
import json

import requests
from common import SOLR, CORE, embed

QUERY_TEXT = "温かい鍋料理が食べたい"
KEYWORD = "鍋"


def show(title, response):
    print(f"\n== {title} ==")
    print(f"  numFound={response['numFound']} numFoundExact={response.get('numFoundExact')}")
    for d in response["docs"]:
        body = d["body"] if len(d["body"]) <= 120 else d["body"][:120] + "…"
        print(f"  {d['id']}: {body} (score={d.get('score')})")


def main():
    vector = embed([QUERY_TEXT], "query")[0]
    vec_str = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
    results = {}

    r = requests.get(f"{SOLR}/{CORE}/select", params={
        "q": f"body:{KEYWORD}", "fl": "id,body,score", "rows": 5,
    }, timeout=30); r.raise_for_status()
    results["lexical"] = r.json()["response"]
    show("キーワード検索 (BM25)", results["lexical"])

    # 768次元ベクトルをGETのクエリ文字列に入れると414 URI Too LongになるためPOSTする
    r = requests.post(f"{SOLR}/{CORE}/select", data={
        "q": f"{{!knn f=vector topK=5}}{vec_str}", "fl": "id,body,score", "rows": 5,
    }, timeout=30); r.raise_for_status()
    results["vector"] = r.json()["response"]
    show("ベクトル検索 (KNN)", results["vector"])

    for k in (60, 10):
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
                "combiner.rrf.k": k,
            },
        }
        r = requests.post(f"{SOLR}/{CORE}/search", json=payload, timeout=30)
        r.raise_for_status()
        results[f"rrf_k{k}"] = r.json()["response"]
        show(f"RRF統合検索 k={k} (CombinedQuerySearchHandler)", results[f"rrf_k{k}"])

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\nsaved to results.json")


if __name__ == "__main__":
    main()
