"""
模型调用模块 (model_client.py)

功能说明：
    - 封装 OpenAI 兼容 API 的调用逻辑
    - 实现指数退避重试机制，应对限流和网络抖动
    - 提供模型输出校验，拒绝空输出和解释性文本
    - 从 markdown 格式响应中提取纯代码内容

重试策略：
    - RateLimitError: 指数退避，最大等待 60 秒
    - APITimeoutError / APIConnectionError: 指数退避，最大等待 30 秒
    - BadRequestError / AuthenticationError: 立即抛出，不重试
"""

from __future__ import annotations

import random
import re
import time

from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)

from .logging_utils import get_logger

logger = get_logger(__name__)


# ============================================================
# 自定义异常
# ============================================================


class ModelOutputError(RuntimeError):
    """模型输出不可用时抛出。

    触发条件：输出为空、包含解释性文本而非纯代码。
    """


# ============================================================
# 模型客户端
# ============================================================


class ModelClient:
    """OpenAI 兼容 API 客户端封装。

    特性：
        - 自动指数退避重试（含随机抖动）
        - 可配置超时和最大重试次数
        - 线程安全，可在 ThreadPoolExecutor 中并发使用
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
    ) -> None:
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_seconds,
        )

    def _backoff_delay(self, attempt: int, base: float = 1.0, cap: float = 60.0) -> float:
        """计算指数退避延迟（含随机抖动）。

        公式: min(base * 2^attempt + jitter, cap)
        抖动范围: [0, 1) 秒，避免多线程同时重试造成惊群效应
        """
        delay = min(base * (2 ** attempt), cap)
        jitter = random.uniform(0, 1)
        return delay + jitter

    def generate(self, prompt: str) -> str:
        """调用模型生成文本，失败时自动重试。

        重试逻辑：
            - 限流错误 (429): 指数退避，上限 60 秒
            - 超时/连接错误: 指数退避，上限 30 秒
            - 服务端错误 (5xx): 指数退避，上限 30 秒
            - 请求错误 (400) / 认证错误 (401): 立即失败
        """
        attempt = 0
        while True:
            started_at = time.monotonic()
            try:
                response = self._client.chat.completions.create(
                    model=self._model,
                    messages=[{"role": "user", "content": prompt}],
                    timeout=self._timeout_seconds,
                )
                elapsed = time.monotonic() - started_at
                content = response.choices[0].message.content or ""

                usage = getattr(response, "usage", None)
                if usage is not None:
                    logger.info(
                        "API 调用成功 model=%s 耗时=%.2fs tokens(prompt/completion/total)=%s/%s/%s",
                        self._model,
                        elapsed,
                        getattr(usage, "prompt_tokens", "?"),
                        getattr(usage, "completion_tokens", "?"),
                        getattr(usage, "total_tokens", "?"),
                    )
                else:
                    logger.info("API 调用成功 model=%s 耗时=%.2fs (无 usage 字段)", self._model, elapsed)
                return content

            except RateLimitError as exc:
                # 限流：使用较长的退避上限
                attempt += 1
                if attempt >= self._max_retries:
                    logger.error("API 限流重试耗尽 attempts=%d err=%s", attempt, exc)
                    raise
                delay = self._backoff_delay(attempt, base=2.0, cap=60.0)
                logger.warning("API 限流，第 %d 次重试，等待 %.2fs", attempt, delay)
                time.sleep(delay)

            except (APITimeoutError, APIConnectionError, InternalServerError) as exc:
                # 网络/服务端临时故障：标准退避
                attempt += 1
                if attempt >= self._max_retries:
                    logger.error("API 临时故障重试耗尽 attempts=%d err=%s", attempt, exc)
                    raise
                delay = self._backoff_delay(attempt, base=1.0, cap=30.0)
                logger.warning(
                    "API 临时故障 (%s)，第 %d 次重试，等待 %.2fs",
                    type(exc).__name__, attempt, delay,
                )
                time.sleep(delay)

            except (BadRequestError, AuthenticationError) as exc:
                # 客户端错误：不可恢复，立即抛出
                logger.error("API 客户端错误，不可重试: %s", exc)
                raise


# ============================================================
# 输出处理函数
# ============================================================


def extract_code_from_response(output: str) -> str:
    """从模型响应中提取纯代码内容。

    处理逻辑：
        1. 尝试匹配 markdown 代码块 (```...```)
        2. 如果找到代码块，返回第一个块的内容
        3. 如果没有代码块，返回去除首尾空白的原始输出
    """
    blocks = re.findall(r"```(?:\w+)?\n(.*?)```", output, re.S)
    return blocks[0].strip() if blocks else output.strip()


def validate_model_output(output: str) -> None:
    """校验模型输出是否为可用的代码内容。

    校验规则：
        1. 输出不能为空
        2. 输出不能是解释性文本（包含特征词则判定为解释）

    异常：
        ModelOutputError - 输出为空或包含解释性文本
    """
    if not output or not output.strip():
        raise ModelOutputError("模型输出为空，请检查 prompt 或模型状态")

    # 解释性文本特征词（中英文）
    explanation_markers = [
        "here is",
        "here's",
        "explanation",
        "analysis",
        "sure,",
        "certainly",
        "i'll",
        "let me",
        "当然",
        "解释",
        "分析如下",
        "以下是",
    ]

    # 只检查前 200 字符，避免代码中的字符串误判
    header = output.strip()[:200].lower()
    for marker in explanation_markers:
        if marker in header:
            raise ModelOutputError(
                f"模型输出疑似解释性文本而非纯代码（检测到: '{marker}'）"
            )
