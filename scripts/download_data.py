"""MIRACL 日本語コーパスのサブセットをダウンロードする。

miracl/miracl-corpus（Apache-2.0、Wikipedia由来パッセージ約695万件）の
公式ファイル miracl-corpus-v1.0-ja/docs-{n}.jsonl.gz を直接ストリーミングで
読み、data/corpus.jsonl に指定件数だけ保存する。

datasets ライブラリ経由だと、datasets>=4 でスクリプト形式のデータセット
（miracl-corpus.py）が読めなくなったため、datasets には依存しない。
"""
import argparse
import gzip
import json
import pathlib

import requests

BASE_URL = (
    "https://huggingface.co/datasets/miracl/miracl-corpus/resolve/main/"
    "miracl-corpus-v1.0-ja/docs-{shard}.jsonl.gz"
)


def iter_docs(limit):
    count = 0
    shard = 0
    while count < limit:
        url = BASE_URL.format(shard=shard)
        with requests.get(url, stream=True, timeout=60) as r:
            if r.status_code == 404:
                break
            r.raise_for_status()
            with gzip.GzipFile(fileobj=r.raw) as gz:
                for line in gz:
                    if count >= limit:
                        break
                    row = json.loads(line)
                    count += 1
                    yield {"id": row["docid"], "title": row["title"], "body": row["text"]}
        shard += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50000)
    ap.add_argument("--out", default="data/corpus.jsonl")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        for i, doc in enumerate(iter_docs(args.limit), start=1):
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")
            if i % 10000 == 0:
                print(f"downloaded {i}/{args.limit}")
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
