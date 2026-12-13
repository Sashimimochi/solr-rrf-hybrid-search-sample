"""キーワード検索・ベクトル検索・RRF統合検索（k=60 / k=10）を順に実行して比較する。

ベクトル化は Python では行わない。ベクトル検索も RRF のベクトル側も、
Solr の knn_text_to_vector クエリパーサがローカル Ollama（Bekko Embedding）
の OpenAI 互換 API を叩いてクエリをベクトル化する。

記事のTODO差し替えに必要な numFound / numFoundExact も表示し、
結果一式を results.json に保存する（そのまま記事へ貼れる形）。
"""
import json

import requests
from common import SOLR, CORE, MODEL_STORE_NAME

QUERY_TEXT = "温かい鍋料理が食べたい"
KEYWORD = "鍋"


def show(title, response):
    print(f"\n== {title} ==")
    print(f"  numFound={response['numFound']} numFoundExact={response.get('numFoundExact')}")
    for d in response["docs"]:
        body = d["body"] if len(d["body"]) <= 120 else d["body"][:120] + "…"
        doc_title = d.get("title", "")
        print(f"  {d['id']} [{doc_title}]: {body} (score={d.get('score')})")


def main():
    results = {}

    r = requests.get(f"{SOLR}/{CORE}/select", params={
        "q": f"body:{KEYWORD}", "fl": "id,body,title,score", "rows": 5,
    }, timeout=30); r.raise_for_status()
    results["lexical"] = r.json()["response"]
    show("キーワード検索 (BM25)", results["lexical"])

    # knn_text_to_vector は POST で送る（クエリ文字列に入れると長くなりやすいため）
    knn_query = f"{{!knn_text_to_vector model={MODEL_STORE_NAME} f=vector topK=5}}{QUERY_TEXT}"
    r = requests.post(f"{SOLR}/{CORE}/select", data={
        "q": knn_query, "fl": "id,body,title,score", "rows": 5,
    }, timeout=30); r.raise_for_status()
    results["vector"] = r.json()["response"]
    show("ベクトル検索 (KNN, Bekko Embedding via Ollama)", results["vector"])

    for k in (60, 10):
        payload = {
            "queries": {
                "lexical": {"lucene": {"query": f"body:{KEYWORD}"}},
                "vector": f"{{!knn_text_to_vector model={MODEL_STORE_NAME} f=vector topK=10}}{QUERY_TEXT}",
            },
            "limit": 5,
            "fields": "id,body,title,score",
            "params": {
                "combiner": True,
                "combiner.query": ["lexical", "vector"],
                "combiner.algorithm": "rrf",
                "combiner.rrf.k": k,
            },
        }
        # 統合検索は専用の /search ハンドラへ送る。/select は通常の
        # SearchHandler に戻してある（/select を CombinedQuerySearchHandler
        # にすると、通常クエリが SolrCloud の分散マージで NPE になるため）。
        r = requests.post(f"{SOLR}/{CORE}/search", json=payload, timeout=30)
        r.raise_for_status()
        results[f"rrf_k{k}"] = r.json()["response"]
        show(f"RRF統合検索 k={k} (CombinedQuerySearchHandler)", results[f"rrf_k{k}"])

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\nsaved to results.json")


if __name__ == "__main__":
    main()
