#!/usr/bin/env bash
set -e  # 遇到错误退出

# 安装项目依赖
if [ -f "pyproject.toml" ]; then
    echo "📦 检测到 pyproject.toml，使用 uv 安装依赖..."
    uv sync --default-index https://mirrors.aliyun.com/pypi/simple/
elif [ -f "requirements.txt" ]; then
    echo "📦 检测到 requirements.txt，使用 uv 安装依赖..."
    uv pip install -r requirements.txt
else
    echo "⚠️ 未找到依赖文件 pyproject.toml 或 requirements.txt"
fi