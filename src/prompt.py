"""
提示词模块 (prompt.py)

功能说明：
    - 加载默认或用户指定的 prompt 模板文件
    - 支持内联文本作为 prompt 来源
    - 将任务描述、源代码、语言信息渲染到模板中
    - 提供 PromptSpec 数据类追踪 prompt 来源

模板变量：
    {task} - 用户指定的任务描述
    {code} - 待处理的源代码片段
    {lang} - 检测到的编程语言名称
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


# ============================================================
# 数据类
# ============================================================


@dataclass(frozen=True)
class PromptSpec:
    """描述最终使用的 prompt 模板及其来源。

    用于日志输出，方便用户确认使用了哪个 prompt。
    """

    template: str   # 模板内容
    source: str     # 来源标识（文件路径或 "inline"）


# ============================================================
# 加载与渲染
# ============================================================


def load_prompt(prompt_file: str | None, prompt_text: str | None) -> PromptSpec:
    """解析 prompt 来源，按优先级加载模板。

    优先级：
        1. 指定的 prompt 文件路径
        2. 内联 prompt 文本
        3. 默认模板文件 prompts/default.md

    异常：
        FileNotFoundError - 指定的文件或默认模板不存在
    """
    if prompt_file:
        path = Path(prompt_file)
        if not path.exists():
            raise FileNotFoundError(f"Prompt 文件不存在: {path}")
        return PromptSpec(template=path.read_text(encoding="utf-8"), source=str(path))

    if prompt_text:
        return PromptSpec(template=prompt_text, source="inline")

    # 回退到默认模板
    default_path = Path("prompts/default.md")
    if not default_path.exists():
        raise FileNotFoundError(f"默认 prompt 模板不存在: {default_path}，请创建或通过 --prompt-file 指定")
    return PromptSpec(template=default_path.read_text(encoding="utf-8"), source=str(default_path))


def render_prompt(template: str, *, task: str, code: str, lang: str) -> str:
    """将任务、代码、语言信息注入 prompt 模板。

    使用 str.format() 进行变量替换，模板中应包含
    {task}、{code}、{lang} 占位符。
    """
    return template.format(task=task, code=code, lang=lang)
