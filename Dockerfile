# ==========================
# Stage 1: Builder
# ==========================
FROM python:3.9-slim as builder

WORKDIR /build

RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --user --no-cache-dir -r requirements.txt


# ==========================
# Stage 2: Runtime
# ==========================
FROM python:3.9-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PATH=/root/.local/bin:$PATH

RUN apt-get update && apt-get install -y \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /root/.local /root/.local

COPY . .

# 创建必要目录
RUN mkdir -p logs data

EXPOSE 5000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
 CMD curl -f http://localhost:5000/health || exit 1

# 启动
CMD ["gunicorn", "-c", "config/gunicorn.conf.py", "wsgi:app"]