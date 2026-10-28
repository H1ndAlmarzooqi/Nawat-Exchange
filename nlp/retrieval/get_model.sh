#!/usr/bin/env bash
# Fetches all-MiniLM-L6-v2 as an ONNX export (Chroma's public mirror; Hugging Face also works
# with sentence-transformers/all-MiniLM-L6-v2) into nlp/retrieval/model/. Not committed: 90 MB.
set -euo pipefail
cd "$(dirname "$0")"
curl -sSfL -o model.tar.gz https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz
echo "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3  model.tar.gz" | sha256sum -c -
mkdir -p model && tar xzf model.tar.gz -C model --strip-components=1 && rm model.tar.gz
