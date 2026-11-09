# MLflow tracking server and model registry for Nawat (proposal Section 8: every release and
# release check is recorded). Same pinned base image as the API; mlflow pinned with hashes.
FROM python:3.12.12-slim@sha256:f3fa41d74a768c2fce8016b98c191ae8c1bacd8f1152870a3f9f87d350920b7c
WORKDIR /mlflow-app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
ENV GIT_PYTHON_REFRESH=quiet
COPY log_history.py .
# runs and the registry in SQLite, files (manifests, prompts, check reports) under /mlflow
CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000", \
     "--backend-store-uri", "sqlite:////mlflow/mlflow.db", \
     "--artifacts-destination", "/mlflow/artifacts", "--serve-artifacts"]
