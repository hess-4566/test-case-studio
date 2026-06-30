"""
统一日志模块 —— 同时输出到控制台和 backend.log 文件。
提供带时间戳、模块标识的结构化日志。
"""
import logging
import os
import sys
import time
from functools import wraps
from typing import Callable

LOG_FILE = os.path.join(os.path.dirname(__file__), "backend.log")

# 根 logger
_logger = logging.getLogger("testcase-platform")
_logger.setLevel(logging.DEBUG)

# 控制台 handler（INFO 级别以上）
_console = logging.StreamHandler(sys.stdout)
_console.setLevel(logging.INFO)
_console.setFormatter(logging.Formatter(
    "%(asctime)s | %(levelname)-5s | %(module)s | %(message)s",
    datefmt="%m-%d %H:%M:%S"
))

# 文件 handler（DEBUG 级别，记录所有细节）
_file = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file.setLevel(logging.DEBUG)
_file.setFormatter(logging.Formatter(
    "%(asctime)s | %(levelname)-5s | %(module)s:%(lineno)d | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
))

_logger.addHandler(_console)
_logger.addHandler(_file)

# 暴露便捷方法
debug = _logger.debug
info = _logger.info
warning = _logger.warning
error = _logger.error
critical = _logger.critical

# ---- 分隔线 ----
SEP = "=" * 60
SEP2 = "-" * 40

def log_section(title: str):
    """记录一个明显的分隔区域"""
    info(SEP)
    info(f"  >>> {title} <<<")
    info(SEP)

def log_step(step_name: str):
    """记录一个步骤标记"""
    info(SEP2)
    info(f"  [STEP] {step_name}")
    info(SEP2)

def log_timing(operation: str, elapsed_sec: float, detail: str = ""):
    """记录操作耗时"""
    info(f"  ⏱ TIMING [{operation}]: {elapsed_sec:.2f}s {detail}")

def log_api_call(provider: str, model: str, prompt_len: int, success: bool, elapsed_sec: float = 0, extra: str = ""):
    """记录一次 API 调用的摘要（用于费用追踪）"""
    status = "✅ SUCCESS" if success else "❌ FAILED"
    cost_estimate = _estimate_cost(provider, model, prompt_len)
    info(f"  💰 API CALL [{provider}/{model}]: {status} | prompt={prompt_len}chars | {elapsed_sec:.2f}s | ~${cost_estimate:.4f} {extra}")

def log_llm_response(content_len: int, content_preview: str, is_error: bool = False):
    """记录 LLM 返回内容摘要"""
    tag = "❌ ERROR" if is_error else "📝 RESPONSE"
    debug(f"  {tag}: len={content_len} | preview: {content_preview[:300]}")

def log_save_summary(points_count: int, cases_count: int, elapsed_sec: float):
    """记录保存阶段摘要"""
    info(f"  💾 SAVE: {points_count} test points + {cases_count} test cases saved in {elapsed_sec:.2f}s")

def _estimate_cost(provider: str, model: str, prompt_chars: int) -> float:
    """估算 API 调用费用（美元）"""
    # 粗略估算：1 token ≈ 2 中文字符 ≈ 4 英文字符
    # 按字符数估算 tokens
    est_tokens = prompt_chars / 2
    # DeepSeek 价格（每百万 token）：
    #   deepseek-chat: $0.27 input / $1.10 output
    #   deepseek-reasoner: $0.55 input / $2.19 output
    # 取中间值 $0.5/M input + $1.5/M output ≈ $2/M total
    if provider == "deepseek":
        if "reasoner" in model.lower():
            rate = 3.0 / 1_000_000  # ~$3/M
        else:
            rate = 2.0 / 1_000_000  # ~$2/M
    else:
        rate = 5.0 / 1_000_000  # GPT-4o ~$5/M
    
    return est_tokens * rate


def timed(operation_name: str = None):
    """装饰器：自动记录函数执行耗时"""
    def decorator(func: Callable):
        op = operation_name or func.__name__
        @wraps(func)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                elapsed = time.perf_counter() - start
                log_timing(op, elapsed, "(ok)")
                return result
            except Exception as e:
                elapsed = time.perf_counter() - start
                log_timing(op, elapsed, f"(FAILED: {e})")
                raise
        return wrapper
    return decorator
