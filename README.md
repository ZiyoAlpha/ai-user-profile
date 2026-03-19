# AI User Profile Agent Server

基于 LangGraph 构建的 AI 智能体平台，用于多源数据分析、用户画像生成和洞察报告。

## 功能特性

- **多源数据分析**：整合用户基础信息、聊天记录、行为数据、问卷数据、消费数据
- **信息点抽取**：从多源数据中提取结构化的用户信息点
- **用户画像生成**：基于信息点生成完整的用户画像侧写
- **洞察分析**：提供关键事件洞察、机会识别和风险预警

## 技术栈

- **框架**: FastAPI + LangGraph
- **语言**: Python 3.12+
- **AI 模型**: 支持通义千问、豆包等大语言模型
- **部署**: Docker + Gunicorn

## 快速开始

### 环境要求

- Python >= 3.12
- UV (Python 包管理器)

### 安装依赖

```bash
# 使用 uv 安装依赖
uv sync

# 或传统方式
pip install -e "."
```

### 配置环境变量

复制环境变量模板：

```bash
cp .env.dev .env.dev.local
```

编辑 `.env.dev.local`，填入你的 API 密钥：

```env
PROJECT_NAME="ai-user-profile"
LOG_LEVEL="DEBUG"

QWEN_API_KEY="your-qwen-api-key-here"
DOUBAO_API_KEY="your-doubao-api-key-here"
```

### 启动服务

```bash
# 开发模式
uv run python -m app.main

# 或使用 FastAPI CLI
uv run fastapi dev app/main.py
```

服务启动后，访问：
- API 文档: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## API 接口

### 1. 多源数据分析

从多源数据中提取结构化信息点。

```http
POST /api/v1/multi-source/analyze
```

**请求示例:**

```json
{
  "user_id": "user_123",
  "basic_info": {"姓名": "张三", "年龄": 30},
  "chat_records": [{"时间": "2024-01-01", "内容": "课程咨询"}],
  "behavior_points": {"登录次数": 10},
  "questionnaire_data": [{"问题": "学习目标", "答案": "提升能力"}],
  "consumption_data": [{"订单金额": 299}]
}
```

### 2. 用户画像洞察

基于信息点生成用户画像和洞察报告。

```http
POST /api/v1/user-insight/analyze
```

**请求示例:**

```json
{
  "user_id": "user_123",
  "chat_info_points": [...],
  "questionnaire_info_points": [...],
  "behavior_info_points": [...],
  "basic_info_points": [...],
  "consumption_info_points": [...]
}
```

### 3. 完整工作流

从原始数据到用户洞察的完整流程。

```http
POST /api/v1/full-user-analysis/analyze
```

更多接口详情，请参考 [API 文档](端口文档.md)。

## Docker 部署

### 构建镜像

```bash
# 构建镜像
bash scripts/build_docker.sh -t v1.0.0

# 或使用 docker 命令
docker build -t ai-user-profile:v1.0.0 -f docker/Dockerfile .
```

### 运行容器

```bash
# 使用脚本运行
bash scripts/run_docker.sh -t v1.0.0 -p 8080

# 或使用 docker 命令
docker run -d \
  -p 8080:8080 \
  -e QWEN_API_KEY=your-api-key \
  -e DOUBAO_API_KEY=your-api-key \
  ai-user-profile:v1.0.0
```

## 项目结构

```
.
├── app/
│   ├── agent/              # 智能体模块
│   │   ├── detection/      # 异常检测智能体
│   │   ├── detection_verify/  # 检测结果验证智能体
│   │   ├── general_agent/  # 通用任务智能体
│   │   ├── info_points/    # 信息点抽取智能体
│   │   └── user_insight/   # 用户洞察智能体
│   ├── core/               # 核心配置
│   ├── llm/                # LLM 客户端
│   ├── middleware/         # 中间件
│   ├── routes/             # API 路由
│   ├── schema/             # 数据模型
│   └── main.py             # 应用入口
├── docker/                 # Docker 配置
├── scripts/                # 脚本工具
├── pyproject.toml          # 项目配置
└── README.md               # 项目说明
```

## 智能体模块说明

| 模块 | 功能描述 |
|------|----------|
| `info_points` | 从聊天记录、问卷、行为数据等多源数据中提取结构化信息点 |
| `user_insight` | 基于信息点生成用户画像、关键事件洞察、机会风险分析 |
| `detection` | 检测用户档案与信息点之间的一致性问题 |
| `detection_verify` | 验证检测结果的可信度 |
| `general_agent` | 通用任务处理，支持工具调用 |

## 开发指南

### 代码规范

项目使用 Ruff 进行代码格式化和检查：

```bash
# 格式化代码
ruff format .

# 检查代码
ruff check .

# 自动修复
ruff check . --fix
```

### 运行测试

```bash
# 运行所有测试
pytest

# 运行特定测试文件
pytest app/test/test_multi_source_api.py
```

## 环境变量说明

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `PROJECT_NAME` | 项目名称 | `ai-user-profile` |
| `LOG_LEVEL` | 日志级别 | `INFO` |
| `QWEN_API_KEY` | 通义千问 API 密钥 | - |
| `QWEN_API_URL` | 通义千问 API 地址 | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| `DOUBAO_API_KEY` | 豆包 API 密钥 | - |
| `DOUBAO_API_URL` | 豆包 API 地址 | `https://ark.cn-beijing.volces.com/api/v3` |

