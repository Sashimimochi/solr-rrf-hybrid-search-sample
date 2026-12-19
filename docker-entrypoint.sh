#!/bin/sh
# Solr が応答するまで待ってからコマンドを実行する
# （docker compose run 直後は Solr の起動が間に合わないことがあるため）
set -e
python - <<'PY'
import os, time, urllib.request

base = os.environ.get("SOLR_URL", "http://localhost:8983/solr").rstrip("/")
for _ in range(60):
    try:
        urllib.request.urlopen(f"{base}/admin/info/system", timeout=2)
        break
    except Exception:
        time.sleep(1)
else:
    print(f"warning: Solr ({base}) に接続できませんでした。そのまま実行します。")
PY
exec "$@"
