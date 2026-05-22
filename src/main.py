"""
CLI 主入口模块 (main.py)

功能说明：
    - 定义 Typer 命令行接口
    - 编排完整的批量代码重写工作流
    - 协调配置、扫描、prompt、模型调用、diff、写回各模块
    - 输出逐步可验证的处理结果

工作流程：
    1. 解析 CLI 参数，加载配置
    2. 扫描目标文件，应用过滤和忽略规则
    3. 并发处理每个文件：加载 prompt → 调用模型 → 生成 diff
    4. 根据 dry-run 设置决定是否写回
    5. 输出处理摘要
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import typer
from pygments.lexers import guess_lexer, guess_lexer_for_filename
from pygments.util import ClassNotFound
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

from .config import CliOverrides, load_config
from .file_scanner import apply_ignore, collect_files, filter_extensions, load_ignore_spec
from .logging_utils import console, get_logger, setup_logging
from .model_client import ModelClient, ModelOutputError, extract_code_from_response, validate_model_output
from .prompt import load_prompt, render_prompt
from .writer import compile_python_file, extract_range, merge_range, safe_write, unified_diff

logger = get_logger(__name__)

# Typer 应用实例
app = typer.Typer(add_completion=False, help="批量代码重写工具 - 使用 LLM 批量转换源代码文件")


# ============================================================
# 辅助函数
# ============================================================


def detect_language(file_path: Path, content: str = "") -> str:
    """基于文件名和内容猜测编程语言。

    使用 Pygments 词法分析器进行检测，
    优先按文件名匹配，失败后按内容特征匹配。
    """
    if not content:
        content = file_path.read_text(encoding="utf-8", errors="ignore")[:10000]
    try:
        return getattr(guess_lexer_for_filename(str(file_path), content), "name", "unknown")
    except ClassNotFound:
        try:
            return getattr(guess_lexer(content), "name", "unknown")
        except ClassNotFound:
            return "unknown"


# ============================================================
# 单文件处理
# ============================================================


def process_file(
    file_path: Path,
    *,
    task: str,
    prompt_file: str | None,
    prompt_text: str | None,
    model_client: ModelClient,
    diff_only: bool,
    dry_run: bool,
    keep_backup: bool,
    range_spec: str | None,
    py_compile_check: bool,
) -> dict:
    """处理单个文件的完整流程。

    步骤：
        1. 读取原始文件内容
        2. 检测编程语言
        3. 加载并渲染 prompt
        4. 提取指定行范围（如有）
        5. 调用模型生成重写结果
        6. 校验模型输出
        7. 合并重写内容到完整文件
        8. 生成 unified diff
        9. 根据模式决定是否写回

    返回：
        包含 file、diff、written、prompt_source 的结果字典
    """
    original = file_path.read_text(encoding="utf-8")
    detected_lang = detect_language(file_path, original)

    # 加载 prompt 模板
    selected = load_prompt(prompt_file, prompt_text)

    # 提取目标代码段
    segment = extract_range(original, range_spec)

    # 渲染 prompt 并调用模型
    prompt = render_prompt(selected.template, task=task, code=segment, lang=detected_lang)
    raw_output = model_client.generate(prompt)

    # 校验模型输出质量
    validate_model_output(raw_output)

    # 提取纯代码并合并
    rewritten_segment = extract_code_from_response(raw_output)
    final_content = merge_range(original, rewritten_segment, range_spec)

    # 生成差异
    diff_text = unified_diff(original, final_content, filename=str(file_path), context=3)

    # 决定是否写回
    should_write = not (dry_run or diff_only)
    if should_write:
        safe_write(file_path, final_content, keep_backup=keep_backup)
        # 对 Python 文件执行编译检查
        if py_compile_check and file_path.suffix.lower() == ".py":
            compile_python_file(file_path)

    return {
        "file": str(file_path),
        "diff": diff_text,
        "written": should_write,
        "prompt_source": selected.source,
    }


# ============================================================
# CLI 命令
# ============================================================


@app.command()
def run(
    task: str = typer.Argument(..., help="要对文件执行的任务描述"),
    paths: list[str] = typer.Argument(..., help="要扫描的文件或目录路径"),
    prompt_file: str | None = typer.Option(None, "--prompt-file", help="Prompt 模板文件路径"),
    prompt_text: str | None = typer.Option(None, "--prompt-text", help="内联 prompt 模板文本"),
    model: str | None = typer.Option(None, "--model", help="覆盖模型名称"),
    max_workers: int | None = typer.Option(None, "--max-workers", help="覆盖并发线程数"),
    extensions: str | None = typer.Option(None, "--extensions", help="逗号分隔的文件扩展名"),
    timeout_seconds: float | None = typer.Option(None, "--timeout", help="API 超时秒数"),
    dry_run: bool = typer.Option(True, "--dry-run/--no-dry-run", help="dry-run 模式（默认开启，不写回文件）"),
    diff_only: bool = typer.Option(False, "--diff-only", help="仅输出 diff，不写回"),
    keep_backup: bool = typer.Option(True, "--keep-backup/--no-backup", help="写回时保留备份文件"),
    range: str | None = typer.Option(None, "--range", help="1-based 行范围，格式: start:end"),
    py_compile_check: bool | None = typer.Option(None, "--py-compile/--no-py-compile", help="对 Python 文件执行编译检查"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="启用 DEBUG 级别日志"),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="只输出警告与错误"),
):
    """批量代码重写工作流主命令。

    默认以 dry-run 模式运行，只显示 diff 不写回文件。
    使用 --no-dry-run 启用实际写回。
    """
    # 初始化日志（必须最先执行）
    setup_logging(verbose=verbose, quiet=quiet)

    # 构建 CLI 覆盖参数
    overrides = CliOverrides(
        model=model,
        max_workers=max_workers,
        extensions=tuple(item.strip() for item in extensions.split(",") if item.strip()) if extensions else None,
        timeout_seconds=timeout_seconds,
        dry_run=dry_run,
        py_compile_check=py_compile_check,
    )

    # 加载合并后的配置
    config = load_config(overrides)

    # 初始化模型客户端
    model_client = ModelClient(
        api_key=config.api_key,
        base_url=config.base_url,
        model=config.model,
        timeout_seconds=config.timeout_seconds,
        max_retries=config.max_retries,
    )

    # 文件扫描与过滤
    candidates = collect_files(paths)
    candidates = filter_extensions(candidates, config.default_extensions)
    candidates = apply_ignore(candidates, load_ignore_spec())

    logger.info("文件数=%d dry_run=%s 模型=%s", len(candidates), config.dry_run_default, config.model)
    if not candidates:
        logger.warning("没有匹配的文件")
        return

    # 并发处理文件
    results: list[dict] = []
    failures: list[dict] = []

    progress_columns = (
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("•"),
        TimeElapsedColumn(),
        TextColumn("•"),
        TimeRemainingColumn(),
    )

    with Progress(*progress_columns, console=console, transient=False) as progress:
        task_id = progress.add_task("处理文件", total=len(candidates))

        with ThreadPoolExecutor(max_workers=config.max_workers) as executor:
            future_to_file = {
                executor.submit(
                    process_file,
                    file_path,
                    task=task,
                    prompt_file=prompt_file,
                    prompt_text=prompt_text,
                    model_client=model_client,
                    diff_only=diff_only,
                    dry_run=config.dry_run_default,
                    keep_backup=keep_backup,
                    range_spec=range,
                    py_compile_check=config.py_compile_check,
                ): file_path
                for file_path in candidates
            }

            # 按完成顺序收集结果
            for future in as_completed(future_to_file):
                file_path = future_to_file[future]
                try:
                    result = future.result()
                    results.append(result)
                    logger.debug("处理完成: %s (written=%s)", result["file"], result["written"])
                except ModelOutputError as exc:
                    failures.append({"file": str(file_path), "error": f"输出校验失败: {exc}"})
                    logger.error("输出校验失败 %s: %s", file_path, exc)
                except Exception as exc:
                    failures.append({"file": str(file_path), "error": str(exc)})
                    logger.exception("处理失败 %s", file_path)
                finally:
                    progress.advance(task_id)

    # 输出结果（直接走 console，避免被 quiet 抑制）
    for result in results:
        console.rule()
        console.print(f"[FILE] {result['file']}")
        console.print(f"[PROMPT] {result['prompt_source']}")
        console.print(result["diff"] or "[NO DIFF] 无变更")
        console.print(f"[WRITE] {'已写回' if result['written'] else '未写回 (dry-run)'}")

    # 输出摘要
    console.rule()
    logger.info("成功=%d 失败=%d", len(results), len(failures))
    for failure in failures:
        logger.error("%s: %s", failure["file"], failure["error"])


if __name__ == "__main__":
    app()
