"""
写回与差异模块 (writer.py)

功能说明：
    - 提取指定行范围的代码片段
    - 将重写后的片段合并回完整文件
    - 生成 unified diff 格式的差异输出
    - 安全写回文件（原子操作 + 备份）
    - 可选的 Python 语法编译检查

安全机制：
    1. 写入前先创建带时间戳的备份
    2. 先写入临时文件，成功后再替换原文件
    3. 写入失败时自动从备份恢复
"""

from __future__ import annotations

import difflib
import shutil
import subprocess
import time
from pathlib import Path


# ============================================================
# 行范围处理
# ============================================================


def extract_range(code: str, range_spec: str | None) -> str:
    """提取指定行范围的代码（1-based，闭区间）。

    参数：
        code - 完整文件内容
        range_spec - 格式为 "start:end"，如 "10:40"

    返回：
        指定范围内的代码行（保留换行符）
        如果 range_spec 为 None，返回完整内容
    """
    if not range_spec:
        return code
    parts = range_spec.split(":")
    if len(parts) != 2:
        raise ValueError(f"行范围格式错误: '{range_spec}'，应为 'start:end'")
    start, end = int(parts[0]), int(parts[1])
    if start < 1 or end < start:
        raise ValueError(f"行范围无效: start={start}, end={end}")
    lines = code.splitlines(keepends=True)
    selected = lines[start - 1 : end]
    return "".join(selected).rstrip("\n")


def merge_range(original: str, new_part: str, range_spec: str | None) -> str:
    """将重写的代码片段合并回原始文件的对应位置。

    合并逻辑：
        1. 如果没有指定范围，直接返回新内容（全文替换）
        2. 如果指定了范围，用新内容替换原文件中对应行
        3. 保持原文件其余部分不变

    这确保了 diff 输出反映的是最终文件与原文件的完整差异。
    """
    if not range_spec:
        return new_part
    parts = range_spec.split(":")
    start, end = int(parts[0]), int(parts[1])
    original_lines = original.splitlines(keepends=True)
    new_lines = new_part.splitlines(keepends=True)

    # 确保最后一行有换行符
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"

    merged = original_lines[: start - 1] + new_lines + original_lines[end:]
    return "".join(merged)


# ============================================================
# Diff 生成
# ============================================================


def unified_diff(original: str, updated: str, *, filename: str, context: int = 3) -> str:
    """生成 unified diff 格式的差异文本。

    参数：
        original - 原始文件内容
        updated - 修改后的文件内容
        filename - 文件路径（用于 diff 头部显示）
        context - 上下文行数（默认 3 行，便于人工审查）

    返回：
        unified diff 字符串，如果无差异则返回空字符串
    """
    diff_lines = list(difflib.unified_diff(
        original.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        n=context,
    ))
    return "".join(diff_lines)


# ============================================================
# 安全写回
# ============================================================


def safe_write(path: Path, content: str, keep_backup: bool = True) -> Path:
    """原子性写入文件，失败时自动恢复。

    写入流程：
        1. 创建带时间戳的备份文件 (*.bak.timestamp)
        2. 将新内容写入临时文件 (*.tmp)
        3. 用临时文件替换原文件（原子操作）
        4. 如果 keep_backup=False，删除备份

    异常恢复：
        如果步骤 3 失败，自动从备份恢复原文件
    """
    timestamp = int(time.time())
    backup = path.with_suffix(path.suffix + f".bak.{timestamp}")
    temp = path.with_suffix(path.suffix + ".tmp")

    # 备份原文件
    shutil.copy2(path, backup)

    try:
        # 写入临时文件后替换
        temp.write_text(content, encoding="utf-8")
        temp.replace(path)
    except Exception:
        # 写入失败，从备份恢复
        shutil.copy2(backup, path)
        if temp.exists():
            temp.unlink()
        raise

    # 按需清理备份
    if not keep_backup:
        backup.unlink(missing_ok=True)

    return backup


# ============================================================
# Python 编译检查
# ============================================================


def compile_python_file(path: Path) -> None:
    """对 Python 文件执行语法级编译检查。

    使用 python -m py_compile 验证文件语法是否正确。
    如果编译失败，subprocess 会抛出 CalledProcessError。
    """
    result = subprocess.run(
        ["python", "-m", "py_compile", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Python 编译检查失败: {path}\n{result.stderr.strip()}"
        )
