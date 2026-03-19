import asyncio
import json
import time
from typing import TypeVar

from loguru import logger
from openai import APIError, APITimeoutError, AsyncOpenAI, RateLimitError
from pydantic import BaseModel

from app.core.config import settings
from app.llm.llm_cost import cal_model_cost

T = TypeVar("T", bound=BaseModel)


class LLMClient:
    def __init__(self, api_key: str, api_base: str, timeout: float = 300.0, max_retries: int = 3):
        self.api_key = api_key
        self.api_base = api_base
        self.max_retries = max_retries
        self.client = AsyncOpenAI(api_key=api_key, base_url=api_base, timeout=timeout, max_retries=0)

    async def _call_llm(
        self,
        model_name: str,
        messages: list[dict],
        temperature: float = 0.5,
        max_tokens: int = 4096,
        response_format: dict | None = None,
        extra_body: dict | None = None,
        top_p: float | None | None = None,
        presence_penalty: float | None | None = None,
    ) -> tuple[str, float]:
        last_exception = None
        for attempt in range(self.max_retries):
            try:
                response = await self.client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format=response_format,
                    extra_body=extra_body,
                    top_p=top_p,
                    presence_penalty=presence_penalty,
                )
                # 成功返回
                logger.debug(
                    f"LLM call succeeded, model: {model_name}, attempt: {attempt + 1}, tokens: {response.usage.total_tokens if response.usage else None}, input_token: {response.usage.prompt_tokens if response.usage else None}, output_token: {response.usage.completion_tokens if response.usage else None}"
                )
                input_token = response.usage.prompt_tokens
                output_token = response.usage.completion_tokens
                cost = cal_model_cost(model_name, input_token, output_token)

                # 调用LLM
                if response.choices[0].message.content:
                    return response.choices[0].message.content, cost
                elif hasattr(response.choices[0].message, "reasoning_content"):
                    return response.choices[0].message.reasoning_content, cost
                logger.warning(f"无有效输出。原始响应: {response}")
                return "", cost
            except RateLimitError as e:
                # 速率限制 - 等待后重试
                last_exception = e
                wait_time = (2**attempt) * 2  # 指数退避：2s, 4s, 8s

                logger.warning(
                    f"Rate limit hit, retrying in {wait_time}s, attempt: {attempt + 1}, max_retries: {self.max_retries}"
                )

                if attempt < self.max_retries - 1:
                    await asyncio.sleep(wait_time)
                    continue
            except APITimeoutError as e:
                # 超时 - 重试
                last_exception = e
                logger.warning(
                    f"Request timeout, retrying in 1s, attempt: {attempt + 1}, max_retries: {self.max_retries}"
                )

                if attempt < self.max_retries - 1:
                    await asyncio.sleep(1)
                    continue
            except APIError as e:
                # API错误
                last_exception = e
                logger.warning(
                    f"API error {e!s}, retrying in 1s, attempt: {attempt + 1}, max_retries: {self.max_retries}"
                )
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(1)
                    continue
            except Exception as e:
                # 其他未预期的错误
                last_exception = e
                logger.error(f"Unexpected error: {e!s}, attempt: {attempt + 1}, model: {model_name}")
                raise e
        # 所有重试都失败了
        logger.error(f"All {self.max_retries} retry attempts failed", extra={"model": model_name})
        raise last_exception

    async def _call_llm_structured(
        self,
        model_name: str,
        messages: list[dict],
        response_model: type[T],
        response_format: dict | None = None,
        temperature: float = 0.5,
        max_tokens: int = 4096,
        extra_body: dict | None = None,
        max_validation_retries: int = 2,
        top_p: float | None | None = None,
        presence_penalty: float | None | None = None,
    ) -> tuple[T, float]:
        """
        结构化输出 - 支持验证失败重试
        """
        start_time = time.time()
        logger.debug(f"开始调用模型: {model_name}, start time: {start_time}")

        total_cost = 0.0
        # 尝试多次（如果验证失败）
        last_error = None
        for validation_attempt in range(max_validation_retries):
            try:
                # 调用LLM
                response, cost = await self._call_llm(
                    model_name,
                    messages,
                    temperature,
                    max_tokens,
                    response_format,
                    extra_body,
                    top_p=top_p,
                    presence_penalty=presence_penalty,
                )

                total_cost += cost
                logger.debug(f"模型调用结束，输出长度：{len(response)}, 原始内容: {response[-500:]}, cost: {cost}元")
            except Exception as e:
                raise e
            try:
                content = response
                # 清理可能的markdown代码块
                content = content.strip()
                if content.startswith("```json"):
                    content = content[7:]
                if content.startswith("```"):
                    content = content[3:]
                if content.endswith("```"):
                    content = content[:-3]
                content = content.strip()

                # 解析JSON
                json_data = json.loads(content)
                if isinstance(json_data, list):
                    item_model = response_model.__args__[0]
                    result = [item_model.model_validate(item) for item in json_data]
                else:
                    result = response_model.model_validate(json_data)

                logger.info(
                    f"模型返回有效结构化输出，第{validation_attempt + 1}次尝试，end time: {time.time()}, total time: {time.time() - start_time}, model: {model_name}"
                )
                return result, total_cost

            except json.JSONDecodeError as e:
                logger.warning(
                    f"JSON解析失败，第{validation_attempt + 1}次重试",
                    extra={"model": model_name},
                )
                last_error = e
                # JSON解析失败，修改prompt重试
                if validation_attempt < max_validation_retries - 1:
                    # 添加错误提示到对话中
                    messages.append({"role": "assistant", "content": content[-100:]})
                    messages.append(
                        {
                            "role": "user",
                            "content": f"输出的json是无效的. Error: {e!s}. 请返回一个有效的json.",
                        }
                    )
                    continue
            except Exception as e:
                logger.warning(
                    f"Pydantic验证失败，第{validation_attempt + 1}次重试",
                    extra={"model": model_name},
                )
                last_error = e
                # Pydantic验证失败
                if validation_attempt < max_validation_retries - 1:
                    messages.append({"role": "assistant", "content": content[-100:]})
                    messages.append(
                        {
                            "role": "user",
                            "content": f"输出的json不符合预期的格式. Error: {e!s}. 请返回符合预期的json，确保所有必填字段都存在且类型正确.",
                        }
                    )
                    continue

        # 所有重试都失败
        raise ValueError(
            f"Failed to get valid structured output after {max_validation_retries} attempts. Last error: {last_error!s}"
        )


class QianwenLLMClient(LLMClient):
    def __init__(self, api_key: str, api_base: str):
        super().__init__(api_key, api_base)

    async def call(
        self,
        system_message: str,
        user_message: str | list,
        model_name: str = "qwen-plus",
        temperature: float = 0.3,
        max_tokens: int = 4096,
        response_format: dict | None = None,
        enable_thinking: bool = False,
    ) -> tuple[str, float]:
        messages = [
            {"role": "system", "content": system_message},
        ]
        if user_message:
            messages.append({"role": "user", "content": user_message})

        extra_body = {"enable_thinking": enable_thinking}
        response, cost = await super()._call_llm(
            model_name, messages, temperature, max_tokens, response_format, extra_body
        )
        return response, cost

    async def call_structured(
        self,
        system_message: str,
        user_message: str,
        response_model: type[T],
        response_format: dict | None = None,
        model_name: str = "qwen-plus",
        temperature: float = 0.3,
        max_tokens: int = 4096,
        enable_thinking: bool = False,
        max_validation_retries: int = 2,
    ) -> tuple[T, float]:
        messages = [
            {"role": "system", "content": system_message},
        ]
        if user_message:
            messages.append({"role": "user", "content": user_message})
        extra_body = {"enable_thinking": enable_thinking}
        result, cost = await self._call_llm_structured(
            model_name,
            messages,
            response_model,
            response_format,
            temperature,
            max_tokens,
            extra_body,
            max_validation_retries=max_validation_retries,
        )
        return result, cost


class DoubaoLLMClient(LLMClient):
    def __init__(self, api_key: str, api_base: str):
        super().__init__(api_key, api_base)

    async def call(
        self,
        system_message: str,
        user_message: str | list,
        model_name: str = "doubao-seed-1.6-flash",
        temperature: float = 0.8,
        max_tokens: int = 4096,
        response_format: dict | None = None,
        enable_thinking: bool = False,
    ) -> tuple[str, float]:
        messages = [
            {"role": "system", "content": system_message},
        ]
        if user_message:
            messages.append({"role": "user", "content": user_message})
        thinking_type = "enabled" if enable_thinking else "disabled"
        extra_body = {
            "thinking": {
                "type": thinking_type,
            }
        }
        response, cost = await super()._call_llm(
            model_name, messages, temperature, max_tokens, response_format, extra_body
        )
        return response, cost

    async def call_structured(
        self,
        system_message: str,
        user_message: str,
        response_model: type[T],
        response_format: dict | None = None,
        model_name: str = "doubao-seed-1.6-flash",
        temperature: float = 0.3,
        max_tokens: int = 4096,
        enable_thinking: bool = False,
        max_validation_retries: int = 2,
    ) -> tuple[T, float]:
        messages = [
            {"role": "system", "content": system_message},
        ]
        if user_message:
            messages.append({"role": "user", "content": user_message})
        thinking_type = "enabled" if enable_thinking else "disabled"
        extra_body = {
            "thinking": {
                "type": thinking_type,
            }
        }
        result, cost = await self._call_llm_structured(
            model_name,
            messages,
            response_model,
            response_format,
            temperature,
            max_tokens,
            extra_body,
            max_validation_retries=max_validation_retries,
        )
        return result, cost


if settings.DOUBAO_API_KEY:
    doubao_llm_client = DoubaoLLMClient(settings.DOUBAO_API_KEY, settings.DOUBAO_API_URL)
    logger.info("Doubao LLM client initialized")
if settings.QWEN_API_KEY:
    qwen_llm_client = QianwenLLMClient(settings.QWEN_API_KEY, settings.QWEN_API_URL)
    logger.info("Qianwen LLM client initialized")
if not doubao_llm_client and not qwen_llm_client:
    logger.error("No LLM client initialized. Please check the API keys.")
    raise ValueError("No LLM client initialized. Please check the API keys.")
