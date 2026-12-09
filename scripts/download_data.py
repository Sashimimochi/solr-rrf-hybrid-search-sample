"""MIRACL 日本語コーパスのサブセットをダウンロードする。

miracl/miracl-corpus（Apache-2.0、Wikipedia由来パッセージ約695万件）を
ストリーミングで読み、data/corpus.jsonl に指定件数だけ保存する。
"""
import argparse
import json
import pathlib
from datasets import load_dataset

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50000)
    ap.add_argument("--out", default="data/corpus.jsonl")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ds = load_dataset("miracl/miracl-corpus", "ja", split="train", streaming=True)
    with out.open("w") as f:
        for i, row in enumerate(ds):
            if i >= args.limit:
                break
            f.write(json.dumps({"id": row["docid"], "title": row["title"], "body": row["text"]},
                               ensure_ascii=False) + "\n")
            if (i + 1) % 10000 == 0:
                print(f"downloaded {i + 1}/{args.limit}")
    print(f"saved to {out}")

if __name__ == "__main__":
    main()
