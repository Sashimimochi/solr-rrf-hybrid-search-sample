"""キーワード検索・ベクトル検索・RRF統合検索（k=60 / k=10）を順に実行して比較する。

ベクトル化は Python では行わない。ベクトル検索も RRF のベクトル側も、
Solr の knn_text_to_vector クエリパーサがローカル Ollama（Bekko Embedding）
の OpenAI 互換 API を叩いてクエリをベクトル化する。

numFound / numFoundExact も表示し、
結果一式を results.json に保存する（そのまま記事へ貼れる形）。
RRF結果には各文書の BM25 / KNN での順位も併記する。
"""
import json

import requests
from common import SOLR, CORE, MODEL_STORE_NAME

QUERY_TEXT = "ゲームのスイッチ本体を欲しがっている"
KEYWORD = "(Switch)"


def show(title, response):
    print(f"\n== {title} ==")
    print(f"  numFound={response['numFound']} numFoundExact={response.get('numFoundExact')}")
    for d in response["docs"]:
        body = d["body"] if len(d["body"]) <= 120 else d["body"][:120] + "…"
        doc_title = d.get("title", "")
        print(f"  {d['id']} [{doc_title}]: {body} (score={d.get('score')})")


def ranks(response):
    """検索レスポンスの docs から {id: 1始まりの順位} を作る。"""
    return {d["id"]: i + 1 for i, d in enumerate(response["docs"])}


def show_rrf(title, response):
    """RRF結果を表示する。各文書の BM25 / KNN での順位も併記する。

    順位は main() で付けた lexical_rank / vector_rank を使う。
    どちらかのリストに入っていない文書は "-" と表示する。
    """
    print(f"\n== {title} ==")
    print(f"  numFound={response['numFound']} numFoundExact={response.get('numFoundExact')}")
    for d in response["docs"]:
        body = d["body"] if len(d["body"]) <= 120 else d["body"][:120] + "…"
        doc_title = d.get("title", "")
        lex = d.get("lexical_rank")
        vec = d.get("vector_rank")
        lex_s = f"#{lex}" if lex else "-"
        vec_s = f"#{vec}" if vec else "-"
        print(f"  {d['id']} [BM25 {lex_s} / KNN {vec_s}] [{doc_title}]: {body} (score={d.get('score')})")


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

    # RRF結果に付ける順位表を作る。RRF のサブクエリと同じ深さ（各10件）で
    # 取り直す。KNN は topK=10 を明示、キーワード側は既定の rows=10。
    # この取得は順位表のためだけで、表示・保存には使わない。
    r = requests.get(f"{SOLR}/{CORE}/select", params={
        "q": f"body:{KEYWORD}", "fl": "id", "rows": 10,
    }, timeout=30); r.raise_for_status()
    lex_rank = ranks(r.json()["response"])
    rank_knn_query = f"{{!knn_text_to_vector model={MODEL_STORE_NAME} f=vector topK=10}}{QUERY_TEXT}"
    r = requests.post(f"{SOLR}/{CORE}/select", data={
        "q": rank_knn_query, "fl": "id", "rows": 10,
    }, timeout=30); r.raise_for_status()
    vec_rank = ranks(r.json()["response"])

    for k in (60, 1):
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
        # 統合検索は専用の /search ハンドラへ送る（/select を
        # CombinedQuerySearchHandler にすると通常クエリが分散マージで NPE になるため）。
        r = requests.post(f"{SOLR}/{CORE}/search", json=payload, timeout=30)
        r.raise_for_status()
        results[f"rrf_k{k}"] = r.json()["response"]
        for d in results[f"rrf_k{k}"]["docs"]:
            d["lexical_rank"] = lex_rank.get(d["id"])
            d["vector_rank"] = vec_rank.get(d["id"])
        show_rrf(f"RRF統合検索 k={k} (CombinedQuerySearchHandler)", results[f"rrf_k{k}"])

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\nsaved to results.json")


if __name__ == "__main__":
    main()

