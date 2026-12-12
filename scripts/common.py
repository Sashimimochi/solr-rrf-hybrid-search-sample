import os

import requests
from sentence_transformers import SentenceTransformer

# ローカル実行時は localhost、app コンテナ内では SOLR_URL=http://solr:8983/solr
SOLR = os.environ.get("SOLR_URL", "http://localhost:8983/solr")
CORE = "idcc"
MODEL_NAME = "intfloat/multilingual-e5-base"

_model = None

def embed(texts, prefix):
    global _model
    if _model is None:
        _model = SentenceTransformer(MODEL_NAME)
    return _model.encode([f"{prefix}: {t}" for t in texts], normalize_embeddings=True).tolist()
