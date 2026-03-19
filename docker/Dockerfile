# 阶段1：构建环境 (添加 AS builder 别名)
FROM python:3.12-slim AS builder

WORKDIR /app/

# 设置环境变量
ENV PYTHONUNBUFFERED=1 \
        PYTHONDONTWRITEBYTECODE=1 \
        PYTHONNOUSERSITE=1 \
        UV_COMPILE_BYTECODE=1 \
        UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /uvx /bin/
# 必须同时复制 uv.lock 以支持 --frozen 参数
COPY pyproject.toml uv.lock ./

# 安装依赖
RUN uv sync --frozen --no-install-project --no-dev --default-index https://mirrors.aliyun.com/pypi/simple/

ENV PYTHONPATH=/app

COPY . .

# 阶段2：运行环境
FROM python:3.12-slim AS runtime

WORKDIR /app

# 从 builder 阶段复制虚拟环境
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app /app

# 显式处理启动脚本位置，确保 CMD 能找到
COPY docker/docker-entrypoint.sh /app/docker/docker-entrypoint.sh
RUN chmod +x /app/docker/docker-entrypoint.sh 

ENV PATH="/app/.venv/bin:$PATH" \
        PYTHONPATH=/app

# 暴露端口
EXPOSE 8080

CMD ["bash", "/app/docker/docker-entrypoint.sh"]
