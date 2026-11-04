FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chmod=a+rX nawat ./nawat
USER nobody
# the worker uses the same image: command "python -m nawat.worker"
CMD ["uvicorn", "nawat.api:app", "--host", "0.0.0.0", "--port", "8000"]
