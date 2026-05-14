FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install --no-cache-dir .

COPY config.example.yaml ./config.example.yaml
COPY fixtures ./fixtures
COPY backgrounds ./backgrounds

CMD ["python", "-m", "app", "scheduler", "--config", "config.example.yaml"]
