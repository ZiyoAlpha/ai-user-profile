from typing import TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Response[T](BaseModel):
    """统一响应模型"""

    code: int = Field(default=200, description="业务状态码")
    message: str = Field(default="success", description="响应消息")
    data: T | None = Field(default=None, description="响应数据")


def success(data=None, message="success", code=200):
    """成功响应"""
    return {"code": code, "message": message, "data": data}


def error(message="error", code=400, data=None):
    """错误响应"""
    return {"code": code, "message": message, "data": data}
