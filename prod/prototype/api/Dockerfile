FROM python:3.12.12-slim@sha256:f3fa41d74a768c2fce8016b98c191ae8c1bacd8f1152870a3f9f87d350920b7c
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY --chmod=a+rX nawat ./nawat
USER nobody
# the worker uses the same image: command "python -m nawat.worker"
CMD ["uvicorn", "nawat.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
