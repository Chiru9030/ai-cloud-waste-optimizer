FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5001 \
    DATA_DIR=/app/data

WORKDIR /app

RUN groupadd --gid 1000 finops \
    && useradd --uid 1000 --gid 1000 --create-home finops \
    && mkdir -p /app/data \
    && chown -R finops:finops /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=finops:finops app ./app
COPY --chown=finops:finops static ./static
COPY --chown=finops:finops main.py .

USER finops

EXPOSE 5001

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5001/api/healthz').read()"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5001"]
