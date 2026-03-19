import os
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

current_dir = os.path.dirname(os.path.abspath(__file__))


class Settings(BaseSettings):
    RUN_ENV: str = f"{os.getenv('RUN_ENV', 'dev')}"

    model_config = SettingsConfigDict(
        env_file=os.path.join(current_dir, "../../", f".env.{os.getenv('RUN_ENV', 'dev')}"),
        env_ignore_empty=True,
        extra="ignore",
    )
    PROJECT_NAME: str = "ai-user-profile"
    API_V1_STR: str = ""

    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FILE_PATH: str = "logs"

    # 千问模型配置
    QWEN_API_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    QWEN_API_KEY: str = ""

    DOUBAO_API_URL: str = "https://ark.cn-beijing.volces.com/api/v3"
    DOUBAO_API_KEY: str = ""


settings = Settings()
