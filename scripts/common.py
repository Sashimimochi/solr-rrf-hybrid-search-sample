import os

import requests

# ローカル実行時は localhost、app コンテナ内では SOLR_URL=http://solr1:8983/solr
SOLR = os.environ.get("SOLR_URL", "http://localhost:8983/solr")
CORE = "miracl-ja"
# Ollama（ローカル実行時は localhost、app コンテナ内では OLLAMA_URL=http://ollama:11434）
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
# Bekko Embedding a25m（384次元、L2正規化済み、多言語、MIT、prefix不要）
MODEL_NAME = "hotchpotch/bekko-embedding-v1-a25m:q8_0"
# Solr の text-to-vector-model-store に登録するモデル名
# （solrconfig.xml の TextToVectorUpdateProcessorFactory / knn_text_to_vector と同じ名前）
MODEL_STORE_NAME = "bekko-ollama"
