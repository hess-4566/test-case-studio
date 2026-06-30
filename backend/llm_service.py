"""
LLM 对话服务 —— 统一 OpenAI 兼容 API 调用。
支持 CodeBuddy / DeepSeek / 任意 OpenAI 兼容接口。
LLM 返回结构化 JSON（reply + actions），后端解析并执行真实数据库操作。
"""
import json
import os
import time
import urllib.request
from typing import Dict, Any
from logger import info, debug, warning, error as log_error, log_api_call, log_llm_response, log_section, log_step


CONFIG_PATH = os.path.join(os.path.dirname(__file__), "llm_config.json")

# ============================================================
# 可执行操作定义（告诉 LLM 它能做什么）
# ============================================================
ACTION_SCHEMA = """
你是一个测试用例管理平台的 AI 助手，你可以直接操作用例数据库。你必须果断执行用户的指令，不要反复追问和确认。

## 核心原则：
- 用户说"删除XX"就立刻删除，不要反问"你确定吗"
- 用户提供了 ID 就直接用 ID，用户提供了标题就通过 match_title 匹配
- 每个回复必须包含 actions 执行具体操作，不要只给文字建议
- 对话历史中用户已经表达过的意图，直接执行不要再问

## 支持的 action 类型：

### 1. update_case_priority — 修改用例优先级
{"type": "update_case_priority", "case_ids": [1,2,3], "priority": "P0"}
- priority 可选值: P0, P1, P2, P3

### 2. update_case_severity — 修改用例严重程度
{"type": "update_case_severity", "case_ids": [1,2], "severity": "high"}
- severity 可选值: critical, high, medium, low

### 3. update_case_status — 修改用例状态
{"type": "update_case_status", "case_ids": [1,2], "status": "active"}
- status 可选值: draft, active, deprecated

### 4. update_case_title — 修改用例标题
{"type": "update_case_title", "case_id": 1, "title": "新标题"}

### 5. update_case_field — 修改用例其他字段
{"type": "update_case_field", "case_ids": [1], "field": "description", "value": "新描述"}
- 支持字段: description, preconditions, test_steps, test_data, expected_result, notes, author, tags

### 6. delete_cases — 删除用例（支持按 ID 或按标题模糊匹配）
按 ID:  {"type": "delete_cases", "case_ids": [217]}
按标题: {"type": "delete_cases", "match_title": "AI测试"}
同时用:  {"type": "delete_cases", "case_ids": [217], "match_title": "AI测试"}

### 7. create_case — 新建用例
{"type": "create_case", "title": "用例名称", "priority": "P2", "test_type": "functional", "severity": "medium", "description": "", "test_point_id": null}
- priority 可选: P0/P1/P2/P3, 默认 P2
- test_type 可选: functional/performance/security/integration/e2e/usability/accessibility/exploratory
- severity 可选: critical/high/medium/low

### 8. create_test_point — 新建测试点
{"type": "create_test_point", "name": "测试点名称", "parent_id": null, "priority": "P2"}

### 9. delete_test_points — 删除测试点
{"type": "delete_test_points", "point_ids": [1,2]}

### 10. reorder_cases — 调整用例排序
{"type": "reorder_cases", "case_ids": [3,1,2]}
- case_ids 按新顺序排列，排第一的 sort_order=0，依次递增

### 11. batch_update_cases — 批量修改用例
{"type": "batch_update_cases", "case_ids": [1,2,3], "changes": {"priority": "P1", "severity": "high"}}

### 12. analyze — 分析/统计（纯文本回复，不需要 action）
- 当用户要求分析、统计、总结时，直接给出专业的文本分析

## 回复格式要求：
- 每次回复必须是合法 JSON：{"reply": "文本回复", "actions": [...]}
- 不要用 ```json 代码块包裹，直接输出 JSON
- reply 用中文，简洁专业，说明已执行的操作和结果
- 删除操作成功后在 reply 中告知删除了什么
"""


# ============================================================
# 可用模型枚举（支持动态更新）
# ============================================================
AVAILABLE_MODELS = {
    "deepseek": [
        {"value": "deepseek-v4-flash", "label": "DeepSeek V4 Flash (快速通用)", "provider": "DeepSeek"},
        {"value": "deepseek-v4-pro", "label": "DeepSeek V4 Pro (增强推理)", "provider": "DeepSeek"},
        {"value": "deepseek-chat", "label": "DeepSeek V3 (通用对话，即将弃用)", "provider": "DeepSeek"},
        {"value": "deepseek-reasoner", "label": "DeepSeek R1 (深度推理，即将弃用)", "provider": "DeepSeek"},
    ],
    "codebuddy": [
        {"value": "gpt-4o", "label": "GPT-4o (最新通用)", "provider": "OpenAI"},
        {"value": "gpt-4o-mini", "label": "GPT-4o-mini (轻量)", "provider": "OpenAI"},
        {"value": "gpt-3.5-turbo", "label": "GPT-3.5 Turbo (快速)", "provider": "OpenAI"},
    ],
}

# 自定义模型列表存储路径
CUSTOM_MODELS_PATH = os.path.join(os.path.dirname(__file__), "custom_models.json")


def get_available_models(provider: str = None) -> dict:
    """获取可用模型列表，合并自定义模型"""
    models = json.loads(json.dumps(AVAILABLE_MODELS))  # deep copy
    # 加载自定义模型
    custom = {}
    if os.path.exists(CUSTOM_MODELS_PATH):
        try:
            with open(CUSTOM_MODELS_PATH, "r", encoding="utf-8") as f:
                custom = json.load(f)
        except Exception:
            pass
    for key in models:
        if key in custom:
            for cm in custom[key]:
                if cm not in models[key]:
                    models[key].append(cm)
    if provider and provider in models:
        return {"models": models[provider], "provider": provider}
    return {"models": models, "provider": provider}


def add_custom_model(provider: str, value: str, label: str = "", provider_label: str = "") -> dict:
    """添加自定义模型"""
    custom = {}
    if os.path.exists(CUSTOM_MODELS_PATH):
        try:
            with open(CUSTOM_MODELS_PATH, "r", encoding="utf-8") as f:
                custom = json.load(f)
        except Exception:
            pass
    if provider not in custom:
        custom[provider] = []
    new_model = {
        "value": value.strip(),
        "label": label.strip() or value.strip(),
        "provider": provider_label.strip() or provider.capitalize(),
    }
    # 去重
    existing = [m for m in custom[provider] if m["value"] == new_model["value"]]
    if existing:
        return {"ok": False, "error": f"模型 {value} 已存在"}
    custom[provider].append(new_model)
    with open(CUSTOM_MODELS_PATH, "w", encoding="utf-8") as f:
        json.dump(custom, f, ensure_ascii=False, indent=2)
    return {"ok": True, "model": new_model}


def _default_config() -> dict:
    return {
        "provider": "codebuddy",
        "comment": "可选值: codebuddy | deepseek",
        "codebuddy": {
            "api_key": "",
            "api_base": "https://api.openai.com/v1",
            "model": "gpt-4o",
            "comment": "CodeBuddy 使用 OpenAI 兼容 API，请填入你的 API 地址和 Key",
        },
        "deepseek": {
            "api_key": "",
            "api_base": "https://api.deepseek.com",
            "model": "deepseek-v4-flash",
        },
    }


def get_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        return _default_config()
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    # 合并默认值，确保 codebuddy 段存在
    default = _default_config()
    for key in ("codebuddy", "deepseek"):
        if key not in cfg:
            cfg[key] = default[key]
        else:
            for sub_key in ("api_key", "api_base", "model"):
                if sub_key not in cfg[key]:
                    cfg[key][sub_key] = default[key][sub_key]
    return cfg


def save_config(config: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def get_current_provider() -> str:
    cfg = get_config()
    return cfg.get("provider", "codebuddy")


def _build_system_prompt(project_name: str, project_description: str, context: str) -> str:
    return f"""你是一个测试用例管理平台的 AI 助手，工作在「{project_name}」项目中。
项目描述：{project_description or '无'}

{context}

{ACTION_SCHEMA}

请用中文回复。每次回复必须是合法的 JSON 格式，不要用 ```json 代码块包裹。"""


def _build_user_prompt(message: str, cases_context: str = "") -> str:
    prompt = f"用户消息：{message}"
    if cases_context:
        prompt += f"\n\n当前项目用例列表参考：\n{cases_context}"
    prompt += "\n\n请以 JSON 格式回复，包含 reply（文本回复）和 actions（操作列表）。"
    return prompt


def chat_with_llm(
    project_name: str,
    project_description: str,
    context: str,
    message: str,
    provider: str = None,
    cases_context: str = "",
) -> Dict[str, Any]:
    """
    调用 LLM，返回 {"reply": "...", "actions": [...]}
    统一通过 OpenAI 兼容 API 调用，provider 决定使用哪套配置（api_key / api_base / model）。
    """
    if provider is None:
        provider = get_current_provider()
    if provider not in ("codebuddy", "deepseek"):
        provider = "codebuddy"

    system_prompt = _build_system_prompt(project_name, project_description, context)
    user_prompt = _build_user_prompt(message, cases_context)

    return _call_openai_compatible(system_prompt, user_prompt, provider)


def _call_openai_compatible(system_prompt: str, user_prompt: str, provider: str) -> Dict[str, Any]:
    """通过 OpenAI 兼容 API 调用 LLM，解析 JSON 返回（用于聊天模式）"""
    raw_content = _call_llm_raw(system_prompt, user_prompt, provider)
    if raw_content.startswith("❌") or raw_content.startswith("⚠️"):
        return {"reply": raw_content, "actions": []}
    return _parse_llm_json(raw_content)


def _call_llm_raw(system_prompt: str, user_prompt: str, provider: str, max_tokens: int = None) -> str:
    """通过 OpenAI 兼容 API 调用 LLM，返回原始文本内容（不做 JSON 解析）。
    供 AI 生成等需要完整 JSON 响应的场景使用。"""
    t_start = time.perf_counter()
    
    cfg = get_config()
    provider_cfg = cfg.get(provider, {})
    api_key = provider_cfg.get("api_key", "") or os.getenv(f"{provider.upper()}_API_KEY", "")
    api_base = provider_cfg.get("api_base", "https://api.openai.com/v1")
    model = provider_cfg.get("model", "gpt-4o")

    total_prompt_len = len(system_prompt) + len(user_prompt)
    info(f"🔵 LLM CALL START: provider={provider}, model={model}, prompt_len={total_prompt_len}, max_tokens={max_tokens}")
    debug(f"  API base: {api_base}")
    debug(f"  System prompt preview: {system_prompt[:200]}...")
    debug(f"  User prompt preview: {user_prompt[:200]}...")

    if not api_key:
        provider_names = {"codebuddy": "CodeBuddy", "deepseek": "DeepSeek"}
        pname = provider_names.get(provider, provider)
        err_msg = f"⚠️ {pname} API Key 未配置！请在 AI 助手设置中配置 API Key。"
        log_api_call(provider, model, total_prompt_len, False, time.perf_counter() - t_start, "NO_API_KEY")
        return err_msg

    # 清理 api_base 前后空白，确保不以 / 结尾，并补全 /chat/completions
    api_base = api_base.strip().rstrip("/")
    if not api_base.endswith("/chat/completions"):
        url = f"{api_base}/chat/completions"
    else:
        url = api_base

    payload_obj = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "response_format": {"type": "json_object"},
    }
    if max_tokens is not None:
        payload_obj["max_tokens"] = max_tokens
    payload = json.dumps(payload_obj).encode("utf-8")
    debug(f"  Request URL: {url}, payload size: {len(payload)} bytes")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )

    try:
        t_conn = time.perf_counter()
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
            elapsed = time.perf_counter() - t_start
            conn_time = time.perf_counter() - t_conn
            
            if not raw or not raw.strip():
                log_api_call(provider, model, total_prompt_len, False, elapsed, "EMPTY_RESPONSE")
                return f"❌ API 返回空响应。\n\nAPI 地址: {url}\n模型: {model}"
            
            result = json.loads(raw)
            content = result["choices"][0]["message"]["content"]
            
            # 记录 token 使用量（如果有的话）
            usage = result.get("usage", {})
            if usage:
                info(f"  Token usage: prompt={usage.get('prompt_tokens', '?')}, completion={usage.get('completion_tokens', '?')}, total={usage.get('total_tokens', '?')}")
            
            log_api_call(provider, model, total_prompt_len, True, elapsed, f"conn={conn_time:.1f}s resp_len={len(content)}")
            log_llm_response(len(content), content, is_error=False)
            
            return content
            
    except json.JSONDecodeError as e:
        elapsed = time.perf_counter() - t_start
        log_error(f"❌ LLM RAW: JSON decode failed: {e}")
        log_api_call(provider, model, total_prompt_len, False, elapsed, "JSON_DECODE_ERROR")
        return f"❌ API 返回内容不是有效 JSON：{e}"
        
    except urllib.error.HTTPError as e:
        elapsed = time.perf_counter() - t_start
        error_body = ""
        try:
            error_body = e.read().decode("utf-8")[:500]
        except Exception:
            pass
        err_msg = f"❌ API 调用失败 (HTTP {e.code})：{error_body}"
        log_error(f"❌ LLM RAW: HTTP {e.code} | {error_body[:300]}")
        log_api_call(provider, model, total_prompt_len, False, elapsed, f"HTTP_{e.code}")
        
        # 特殊错误码处理
        if e.code == 402:
            warning("💸 DEEPSEEK 余额不足！(HTTP 402 Payment Required) 请充值后重试。")
        elif e.code == 429:
            warning("⏳ API 频率限制 (HTTP 429)！请稍后重试。")
        elif e.code == 401:
            warning("🔑 API Key 无效 (HTTP 401)！请检查 Key 是否正确。")
        elif e.code == 503:
            warning("🔧 服务暂时不可用 (HTTP 503)！请稍后重试。")
            
        return err_msg
        
    except urllib.error.URLError as e:
        elapsed = time.perf_counter() - t_start
        reason = str(e.reason)
        hint = ""
        if "10054" in reason or "10060" in reason or "Connection refused" in reason or "reset" in reason.lower():
            hint = f"\n\n💡 提示：当前 API 地址 ({api_base}) 无法连接。"
        err_msg = f"❌ AI 连接失败：{reason}{hint}"
        log_error(f"❌ LLM RAW: URL Error: {reason}")
        log_api_call(provider, model, total_prompt_len, False, elapsed, f"URL_ERROR:{reason[:50]}")
        return err_msg
        
    except Exception as e:
        elapsed = time.perf_counter() - t_start
        err_msg = f"❌ AI 调用失败：{str(e)}"
        log_error(f"❌ LLM RAW: Unexpected error: {type(e).__name__}: {e}")
        log_api_call(provider, model, total_prompt_len, False, elapsed, f"UNEXPECTED:{type(e).__name__}")
        return err_msg


def _parse_llm_json(content: str) -> Dict[str, Any]:
    """解析 LLM 返回的 JSON"""
    try:
        content = content.strip()
        # 清理可能的 markdown 代码块
        if content.startswith("```"):
            lines = content.split("\n")
            content = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        data = json.loads(content)
        debug(f"  LLM JSON parsed: reply_len={len(data.get('reply',''))}, actions_count={len(data.get('actions',[]))}")
        return {
            "reply": data.get("reply", ""),
            "actions": data.get("actions", []),
        }
    except json.JSONDecodeError:
        warning(f"  LLM JSON parse failed, returning raw text. content_preview: {content[:200]}")
        return {"reply": content, "actions": []}


def detect_llm_availability() -> str:
    """检测可用的 LLM provider"""
    cfg = get_config()
    provider = cfg.get("provider", "codebuddy")
    # 优先检查当前 provider 是否有 key
    provider_cfg = cfg.get(provider, {})
    api_key = provider_cfg.get("api_key", "") or os.getenv(f"{provider.upper()}_API_KEY", "")
    if api_key:
        return provider
    # 回退检查另一个 provider
    other = "deepseek" if provider == "codebuddy" else "codebuddy"
    other_cfg = cfg.get(other, {})
    other_key = other_cfg.get("api_key", "") or os.getenv(f"{other.upper()}_API_KEY", "")
    if other_key:
        return other
    return provider
