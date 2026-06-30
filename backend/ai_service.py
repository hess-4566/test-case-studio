"""
AI 用例生成服务 —— 基于 LLM 的专业测试点拆分 + 用例生成。
流程：PRD → LLM 理解 → 树形拆分测试点（按模块+场景+测试方法） → 为每个测试点生成用例

核心改进：从硬编码模板引擎改为 LLM 驱动，融入专业测试方法论：
- 功能模块分解（真实业务模块而非通用CRUD模板）
- 测试场景分类（正常流程/边界值/异常场景/权限/状态流转）
- 等价类划分 + 边界值分析 + 状态迁移 + 场景法
- 基于业务重要度 + 使用频率 + 风险等级的优先级评估
"""

import json
import os
import time
from typing import List, Dict, Any, Tuple, Optional, Union
from llm_service import _call_openai_compatible, _call_llm_raw, get_current_provider, get_config
from logger import info, debug, warning, error as log_error, log_section, log_step, log_timing, log_save_summary


# ============================================================
# 专业测试点拆分 Prompt —— 融入测试方法论
# ============================================================
POINT_SPLIT_SYSTEM_PROMPT = """你是一位资深测试架构师，拥有10年以上的软件测试经验。你的任务是根据需求文档（PRD）拆分出专业的测试点树。

## 拆分方法论（必须严格遵循）：

### 1. 第一层：功能模块识别
- 从 PRD 中提取**真实的功能模块/页面/菜单**，不要用泛化的"新增/编辑/删除"作为模块名
- 模块命名要具体，如"公告列表页"、"门店任务清单"、"消息中心"而非"列表功能"
- 每个模块用 P0/P1/P2/P3 标注优先级（P0=核心业务，P3=辅助功能）

### 2. 第二层：测试场景分类（对每个模块）
按以下维度拆分测试场景：
- **正常流程**：用户正常操作的 Happy Path
- **边界条件**：输入边界值（最大/最小/空/特殊字符）、时间边界
- **异常场景**：网络异常、服务异常、数据异常、并发冲突
- **权限控制**：不同角色/数据权限的操作差异
- **状态流转**：业务状态的变化路径（如 未发布→已发布→已取消）
- **数据校验**：必填项、格式校验、业务规则校验

### 3. 第三层：具体测试点（叶子节点）
对每个场景，运用以下测试设计方法拆出具体的、可执行的测试点：
- **等价类划分法**：将输入域划分为有效等价类和无效等价类
- **边界值分析法**：对数值/日期/字符串长度取边界值（最小值、最小值-1、最大值、最大值+1）
- **场景法**：基于业务流程设计端到端场景
- **状态迁移法**：分析状态变化路径，覆盖合法迁移和非法迁移
- **判定表/因果图**：对复杂业务规则组合条件

### 4. 测试点命名规范
- 叶子测试点要**具体、可执行**，如"输入30个字符的公告名称提交，验证保存成功"而非"验证输入"
- 包含具体的数据值或操作，让测试人员一看就知道怎么做
- 格式：`[条件/场景] + 具体操作 + 验证点`

## 输出格式（严格 JSON）：
{
  "points_tree": [
    {
      "name": "功能模块名称",
      "description": "模块说明，含业务范围和测试重点",
      "priority": "P0|P1|P2|P3",
      "children": [
        {
          "name": "测试场景名称（如：正常流程、边界条件、权限控制等）",
          "description": "场景说明",
          "priority": "P0|P1|P2|P3",
          "children": [
            {
              "name": "具体测试点（如：输入30个字符的公告名称提交，验证保存成功）",
              "description": "详细的测试点说明，包含测试方法和预期",
              "priority": "P0|P1|P2|P3",
              "children": []
            }
          ]
        }
      ]
    }
  ],
  "analysis": "简要说明你的拆分思路和关键测试策略"
}

## 关键原则：
1. 测试点要贴合 PRD 的具体业务，不要生搬硬套通用模板
2. 每个叶子测试点都应该是可独立执行、可验证的
3. 优先级标注要合理：P0=核心流程必测，P1=重要功能，P2=一般场景，P3=边缘场景
4. 如果 PRD 描述了状态流转，务必覆盖所有合法/非法状态变更
5. 如果 PRD 描述了权限控制，务必覆盖不同角色的数据隔离
6. 如果 PRD 描述了多条件组合，务必覆盖组合场景"""


CASE_GENERATE_SYSTEM_PROMPT = """你是一位资深测试工程师，擅长编写高质量、可执行的测试用例。

## 测试用例编写规范：
1. **前置条件**：明确写出执行该用例前必须满足的条件
2. **测试步骤**：每一步都要具体、可操作，包含具体的输入值
3. **预期结果**：每一步都要有明确的、可验证的预期结果
4. **测试数据**：给出具体的测试数据（如 "13000000001" 而非 "手机号"）
5. **优先级**：P0=核心流程必须通过，P1=重要功能，P2=一般，P3=边缘
6. **严重程度**：critical=影响核心流程，high=功能缺陷，medium=一般问题，low=建议优化

## 输出格式（严格 JSON）：
{
  "cases": [
    {
      "title": "具体场景的用例标题（不超过30字）",
      "description": "测试目的和覆盖点说明",
      "preconditions": "前置条件",
      "test_steps": [
        {"step": 1, "action": "具体操作步骤", "expected": "预期结果"}
      ],
      "test_data": "需要的测试数据",
      "test_type": "functional|integration|e2e|performance|security|usability",
      "priority": "P0|P1|P2|P3",
      "severity": "critical|high|medium|low",
      "expected_result": "最终预期结果",
      "tags": "逗号分隔的标签"
    }
  ]
}"""


# ============================================================
# 一次调用同时拆分+生成用例 —— 大幅减少耗时
# ============================================================
ONE_SHOT_SYSTEM_PROMPT = """你是一位资深测试架构师，拥有10年以上的软件测试经验。你的任务是根据需求文档（PRD）同时完成测试点拆分和用例生成。

## 工作流程：
1. 先按功能模块 → 测试场景 → 具体测试点 拆分出树形测试点结构
2. 再为每个叶子测试点编写 1-2 条可直接执行的测试用例

## 拆分方法论：
- 第一层：从 PRD 中提取真实的功能模块/页面，命名要具体（如"公告列表页"而非"列表功能"）
- 第二层：按正常流程/边界条件/异常场景/权限控制/状态流转/数据校验 拆分测试场景
- 第三层：具体可执行的测试点，如"输入30个字符的公告名称提交，验证保存成功"
- 叶子测试点总数控制在 20-40 个（聚焦核心业务，避免过度拆分）

## 用例编写规范：
- 前置条件：明确执行前必须满足的条件
- 测试步骤：每一步都要具体可操作，包含具体输入值
- 预期结果：每一步都要有明确可验证的预期结果
- 测试数据：给出具体数据（如 "13000000001" 而非 "手机号"）

## 输出格式（严格 JSON）：
{
  "points_tree": [
    {
      "name": "功能模块名称",
      "description": "模块说明",
      "priority": "P0|P1|P2|P3",
      "children": [
        {
          "name": "测试场景名称",
          "description": "场景说明",
          "priority": "P0|P1|P2|P3",
          "children": [
            {
              "name": "具体测试点",
              "description": "详细说明",
              "priority": "P0|P1|P2|P3",
              "children": []
            }
          ]
        }
      ]
    }
  ],
  "cases": [
    {
      "point_name": "对应的叶子测试点名称（必须完全一致）",
      "title": "用例标题（不超过30字）",
      "description": "测试目的和覆盖点说明",
      "preconditions": "前置条件",
      "test_steps": [{"step": 1, "action": "具体操作步骤", "expected": "预期结果"}],
      "test_data": "需要的测试数据",
      "test_type": "functional|integration|e2e|performance|security|usability",
      "priority": "P0|P1|P2|P3",
      "severity": "critical|high|medium|low",
      "expected_result": "最终预期结果",
      "tags": "逗号分隔的标签"
    }
  ]
}

## 关键原则：
1. 测试点要贴合 PRD 的具体业务，不要生搬硬套通用模板
2. 叶子测试点控制在 20-40 个，每个叶子点生成 1-2 条用例
3. cases 数组中的 point_name 必须与叶子测试点名称完全一致
4. 优先级合理：P0=核心流程必测，P1=重要功能，P2=一般场景，P3=边缘场景"""


import threading
import uuid

# 全局取消令牌: task_id -> cancel_event
_cancel_events: Dict[str, threading.Event] = {}

def get_cancel_event(task_id: str) -> threading.Event:
    """获取或创建取消事件"""
    if task_id not in _cancel_events:
        _cancel_events[task_id] = threading.Event()
    return _cancel_events[task_id]

def cancel_task(task_id: str):
    """取消指定任务"""
    evt = _cancel_events.get(task_id)
    if evt:
        evt.set()

def cleanup_task(task_id: str):
    """清理取消事件"""
    _cancel_events.pop(task_id, None)


def build_local_generation(
    project_name: str,
    project_description: str,
    prd_context: str,
    test_types: List[str],
    progress_callback=None,
    cancel_event: threading.Event = None,
    use_local_engine: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    生成测试点树 + 用例。
    优化：一次 LLM 调用同时完成拆分+用例生成，大幅减少耗时。
    
    参数：
    - use_local_engine: 是否允许使用本地规则引擎。
      * True: LLM 不可用时自动回退到本地规则引擎
      * False (默认): 仅使用 LLM，失败时报错不自动回退
    
    支持 progress_callback(stage, current, total, message) 进度回调。
    支持 cancel_event 取消。
    """
    t_start = time.perf_counter()
    log_section(f"AI GENERATION START: {project_name}")
    info(f"  Project: {project_name}, desc: {project_description[:100]}")
    info(f"  PRD context length: {len(prd_context)} chars")
    info(f"  Test types: {test_types}")
    info(f"  Use local engine fallback: {use_local_engine}")
    
    if cancel_event is None:
        cancel_event = threading.Event()

    if progress_callback:
        progress_callback("parsing", 0, 1, "正在调用 AI 分析文档并生成测试用例...")
    
    # 尝试一次 LLM 调用完成拆分+用例生成
    log_step("Step 1: One-shot split + generate (一次调用)")
    t1 = time.perf_counter()
    points_tree, all_cases = _llm_split_and_generate(project_name, project_description, prd_context, test_types)
    elapsed_one_shot = time.perf_counter() - t1
    log_timing("One-shot LLM call", elapsed_one_shot, f"success={points_tree is not None and all_cases is not None}")
    
    if cancel_event.is_set():
        warning("  Task cancelled after one-shot attempt")
        raise InterruptedError("任务已取消")
    
    if points_tree is not None and all_cases is not None:
        leaf = _collect_leaf_points(points_tree)
        info(f"  ✅ One-shot success: {len(leaf)} leaf points, {len(all_cases)} cases")
        if progress_callback:
            progress_callback("generating", len(all_cases), len(all_cases),
                f"AI 已生成 {len(leaf)} 个测试点、{len(all_cases)} 条用例")
        total_elapsed = time.perf_counter() - t_start
        log_save_summary(len(leaf), len(all_cases), total_elapsed)
        return points_tree, all_cases
    
    # LLM 一步法失败，尝试两步法
    warning("  ⚠️ One-shot failed, falling back to two-step method")
    if progress_callback:
        progress_callback("parsing", 0, 1, "正在解析文档并拆分测试点...")
    
    log_step("Step 2a: Split test points (拆分测试点)")
    t2 = time.perf_counter()
    points_tree = _llm_split_test_points(
        project_name, project_description, prd_context, use_local_engine
    )
    elapsed_split = time.perf_counter() - t2
    log_timing("Split test points", elapsed_split)
    
    if cancel_event.is_set():
        warning("  Task cancelled after split step")
        raise InterruptedError("任务已取消")
    
    # 检查是否是本地引擎回退的结果
    _is_local_fallback = getattr(points_tree, '_local_fallback', False) if hasattr(points_tree, '_local_fallback') else False
    if _is_local_fallback:
        warning("  Using LOCAL ENGINE fallback for test points")
    
    leaf_points = _collect_leaf_points(points_tree)
    total_points = len(leaf_points)
    info(f"  Split result: {total_points} leaf points")
    
    if total_points == 0:
        warning("  ⚠️ No leaf points generated, returning empty")
        return points_tree, []
    
    # 增大 batch_size 减少调用轮次
    batch_size = 15
    all_cases = []
    completed = 0
    batch_count = (total_points + batch_size - 1) // batch_size
    
    log_step(f"Step 2b: Generate cases ({batch_count} batches, {total_points} points)")
    t_gen_start = time.perf_counter()
    
    for batch_idx, batch_start in enumerate(range(0, total_points, batch_size)):
        if cancel_event.is_set():
            warning(f"  Task cancelled at batch {batch_idx+1}/{batch_count}")
            raise InterruptedError("任务已取消")
        
        batch = leaf_points[batch_start:batch_start + batch_size]
        t_batch = time.perf_counter()
        
        if progress_callback:
            progress_callback("generating", completed, total_points,
                f"正在生成用例 ({completed}/{total_points})...")
        
        cases_for_batch = _llm_generate_cases_batch(
            project_name, project_description, batch, test_types, cancel_event, use_local_engine
        )
        
        batch_elapsed = time.perf_counter() - t_batch
        
        for case_group in cases_for_batch:
            point_name = case_group.get("_point_name", "")
            cases = case_group.get("_cases", [])
            for c in cases:
                c["_point_name"] = point_name
                c["_point_path"] = point_name
            all_cases.extend(cases)
        
        completed += len(batch)
        info(f"  Batch {batch_idx+1}/{batch_count}: {len(cases_for_batch)} groups, {sum(len(g.get('_cases',[])) for g in cases_for_batch)} cases, {batch_elapsed:.1f}s")
        
        if progress_callback:
            progress_callback("generating", completed, total_points,
                f"已生成 {len(all_cases)} 条用例 ({completed}/{total_points} 个测试点)")
    
    total_elapsed = time.perf_counter() - t_start
    info(f"  ✅ Two-step complete: {total_points} points → {len(all_cases)} cases")
    log_save_summary(total_points, len(all_cases), total_elapsed)
    
    return points_tree, all_cases


def _llm_generate_cases_batch(
    project_name: str,
    project_description: str,
    batch_points: List[Dict[str, Any]],
    test_types: List[str],
    cancel_event: threading.Event = None,
    use_local_engine: bool = False,
) -> List[Dict[str, Any]]:
    """
    批量调用 LLM 为多个测试点生成用例。
    当 use_local_engine=True 时，LLM 不可用会自动回退到本地规则引擎；
    当 use_local_engine=False 时，LLM 不可用则抛出异常。
    返回 [{_point_name: "...", _cases: [...]}, ...]
    """
    types_str = "、".join(test_types)
    
    points_text = ""
    for i, pt in enumerate(batch_points):
        points_text += f"{i+1}. 测试点：{pt['name']}\n   描述：{pt.get('description', '')}\n\n"
    
    user_prompt = f"""请为以下 {len(batch_points)} 个测试点分别编写测试用例。

## 项目信息
- 项目名称：{project_name}
- 项目描述：{project_description}

## 测试点列表
{points_text}

## 要求
- 需要生成的测试类型：{types_str}
- 每个测试点生成 1-2 条用例
- 测试步骤要具体，包含具体输入值和预期结果

## 输出格式（严格 JSON）：
{{
  "results": [
    {{
      "point_name": "测试点名称（与上面保持一致）",
      "cases": [
        {{
          "title": "具体场景的用例标题（不超过30字）",
          "description": "测试目的和覆盖点说明",
          "preconditions": "前置条件",
          "test_steps": [{{"step": 1, "action": "具体操作步骤", "expected": "预期结果"}}],
          "test_data": "需要的测试数据",
          "test_type": "functional|integration|e2e|performance|security|usability",
          "priority": "P0|P1|P2|P3",
          "severity": "critical|high|medium|low",
          "expected_result": "最终预期结果",
          "tags": "逗号分隔的标签"
        }}
      ]
    }}
  ]
}}

请严格按照 JSON 格式输出，results 数组中的 point_name 必须与上面测试点列表的名称完全一致。"""

    try:
        result = _call_openai_with_prompt(
            system_prompt=CASE_GENERATE_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_key="results",
        )
        
        if result and len(result) > 0:
            output = []
            for r in result:
                point_name = r.get("point_name", "")
                cases_raw = r.get("cases", [])
                cleaned_cases = []
                for c in cases_raw:
                    case = {
                        "title": c.get("title", f"{point_name} - 测试"),
                        "description": c.get("description", ""),
                        "preconditions": c.get("preconditions", ""),
                        "test_steps": json.dumps(c.get("test_steps", []), ensure_ascii=False),
                        "test_data": c.get("test_data", ""),
                        "test_type": c.get("test_type", test_types[0] if test_types else "functional"),
                        "priority": c.get("priority", "P2"),
                        "severity": c.get("severity", "medium"),
                        "tags": c.get("tags", f"{project_name},{point_name}"),
                        "expected_result": c.get("expected_result", ""),
                    }
                    cleaned_cases.append(case)
                output.append({"_point_name": point_name, "_cases": cleaned_cases})
            return output
    except Exception as e:
        print(f"[AI Service] LLM 批量生成用例失败: {e}，回退到逐点规则引擎")
    
    # 根据 use_local_engine 决定是否回退
    if use_local_engine:
        output = []
        for pt in batch_points:
            if cancel_event and cancel_event.is_set():
                break
            cases = _rule_based_cases(project_name, project_description,
                pt["name"], pt.get("description", ""), test_types)
            output.append({"_point_name": pt["name"], "_cases": cases})
        return output
    else:
        raise RuntimeError(
            "AI 生成用例失败：LLM 服务不可用，且未启用本地规则引擎回退。"
            "请在 AI 模式中选择「本地引擎」以使用规则引擎生成，或检查 LLM API 配置。"
        )




def _llm_split_and_generate(
    project_name: str,
    project_description: str,
    prd_context: str,
    test_types: List[str],
) -> Tuple[Optional[List[Dict]], Optional[List[Dict]]]:
    """
    一次 LLM 调用同时完成测试点拆分 + 用例生成。
    成功返回 (points_tree, cases)，失败返回 (None, None)。
    """
    types_str = "、".join(test_types)
    user_prompt = f"""请根据以下需求文档，同时完成测试点拆分和用例生成。

## 项目信息
- 项目名称：{project_name}
- 项目描述：{project_description}

## 需要生成的测试类型
{types_str}

## 需求文档内容
{prd_context[:12000]}

请严格按照 JSON 格式输出，包含 points_tree 和 cases 两个字段。"""

    try:
        result = _call_openai_with_prompt(
            system_prompt=ONE_SHOT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_key=None,  # 取整个 JSON 对象
        )
        if not isinstance(result, dict):
            return None, None
        
        points_tree_raw = result.get("points_tree", [])
        cases_raw = result.get("cases", [])
        
        if not points_tree_raw and not cases_raw:
            # 可能 response_key 返回了列表，尝试整个对象
            return None, None
        
        # 验证并清理测试点树
        points_tree = _validate_and_clean_tree(points_tree_raw)
        if not points_tree:
            return None, None
        
        # 收集叶子点名称
        leaf_points = _collect_leaf_points(points_tree)
        leaf_names = {p["name"] for p in leaf_points}
        
        # 清理用例，关联测试点
        all_cases = []
        for c in cases_raw:
            point_name = c.get("point_name", "")
            # 如果 point_name 不在叶子点中，尝试模糊匹配
            if point_name not in leaf_names:
                for ln in leaf_names:
                    if point_name in ln or ln in point_name:
                        point_name = ln
                        break
            if not point_name and leaf_names:
                point_name = list(leaf_names)[0]
            
            case = {
                "title": c.get("title", f"测试用例"),
                "description": c.get("description", ""),
                "preconditions": c.get("preconditions", ""),
                "test_steps": json.dumps(c.get("test_steps", []), ensure_ascii=False),
                "test_data": c.get("test_data", ""),
                "test_type": c.get("test_type", test_types[0] if test_types else "functional"),
                "priority": c.get("priority", "P2"),
                "severity": c.get("severity", "medium"),
                "tags": c.get("tags", f"{project_name},{point_name}"),
                "expected_result": c.get("expected_result", ""),
                "_point_name": point_name,
                "_point_path": point_name,
            }
            all_cases.append(case)
        
        return points_tree, all_cases
        
    except Exception as e:
        print(f"[AI Service] 一次调用拆分+生成失败: {e}")
        return None, None


def _llm_split_test_points(
    project_name: str,
    project_description: str,
    prd_context: str,
    use_local_engine: bool = False,
) -> List[Dict[str, Any]]:
    """调用 LLM 进行专业的测试点树拆分。
    当 use_local_engine=True 时，LLM 不可用会自动回退到本地规则引擎；
    当 use_local_engine=False 时，LLM 不可用则抛出异常。"""
    user_prompt = f"""请根据以下需求文档，按专业测试方法论拆分测试点树。

## 项目信息
- 项目名称：{project_name}
- 项目描述：{project_description}

## 需求文档内容
{prd_context[:8000]}

请严格按照 JSON 格式输出测试点树。"""

    try:
        result = _call_openai_with_prompt(
            system_prompt=POINT_SPLIT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_key="points_tree",
        )
        
        if result and len(result) > 0:
            # 验证并清理结果
            cleaned = _validate_and_clean_tree(result)
            if cleaned:
                return cleaned
    except Exception as e:
        print(f"[AI Service] LLM 拆分测试点失败: {e}，回退到规则引擎")
    
    # 根据 use_local_engine 决定是否回退
    if use_local_engine:
        return _rule_based_split(project_name, project_description, prd_context)
    else:
        raise RuntimeError(
            "AI 生成失败：LLM 服务不可用，且未启用本地规则引擎回退。"
            "请在 AI 模式中选择「本地引擎」以使用规则引擎生成，或检查 LLM API 配置。"
        )


def _llm_generate_cases(
    project_name: str,
    project_description: str,
    point_name: str,
    point_description: str,
    test_types: List[str],
    use_local_engine: bool = False,
) -> List[Dict[str, Any]]:
    """调用 LLM 为测试点生成用例。
    当 use_local_engine=True 时，LLM 不可用会自动回退到本地规则引擎；
    当 use_local_engine=False 时，LLM 不可用则抛出异常。"""
    types_str = "、".join(test_types)
    user_prompt = f"""请为以下测试点编写测试用例。

## 项目信息
- 项目名称：{project_name}
- 项目描述：{project_description}

## 测试点
- 名称：{point_name}
- 描述：{point_description}

## 要求
- 需要生成的测试类型：{types_str}
- 每种类型生成 1-2 条用例
- 测试步骤要具体，包含具体输入值和预期结果

请严格按照 JSON 格式输出。"""

    try:
        result = _call_openai_with_prompt(
            system_prompt=CASE_GENERATE_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_key="cases",
        )
        
        if result and len(result) > 0:
            cleaned_cases = []
            for c in result:
                case = {
                    "title": c.get("title", f"{point_name} - 测试"),
                    "description": c.get("description", ""),
                    "preconditions": c.get("preconditions", ""),
                    "test_steps": json.dumps(c.get("test_steps", []), ensure_ascii=False),
                    "test_data": c.get("test_data", ""),
                    "test_type": c.get("test_type", test_types[0] if test_types else "functional"),
                    "priority": c.get("priority", "P2"),
                    "severity": c.get("severity", "medium"),
                    "tags": c.get("tags", f"{project_name},{point_name}"),
                    "expected_result": c.get("expected_result", ""),
                }
                cleaned_cases.append(case)
            return cleaned_cases
    except Exception as e:
        print(f"[AI Service] LLM 生成用例失败: {e}，回退到规则引擎")
    
    # 根据 use_local_engine 决定是否回退
    if use_local_engine:
        return _rule_based_cases(project_name, project_description, point_name, point_description, test_types)
    else:
        raise RuntimeError(
            "AI 生成用例失败：LLM 服务不可用，且未启用本地规则引擎回退。"
            "请在 AI 模式中选择「本地引擎」以使用规则引擎生成，或检查 LLM API 配置。"
        )


def _call_openai_with_prompt(
    system_prompt: str,
    user_prompt: str,
    response_key: Optional[str],
    max_retries: int = 2,
) -> Optional[Any]:
    """
    调用 LLM 并解析 JSON 响应。
    直接获取原始 LLM 返回内容（不经聊天格式解析），然后从完整 JSON 中提取数据。
    - response_key 指定时返回 data[response_key]
    - response_key 为 None 时返回整个解析后的 JSON 对象/数组
    带重试机制，解析失败时自动重试。
    """
    
    provider = get_current_provider()
    info(f"🔵 AI SERVICE CALL: provider={provider}, response_key={response_key}, max_retries={max_retries}")
    debug(f"  System prompt preview ({len(system_prompt)} chars): {system_prompt[:150]}...")
    debug(f"  User prompt preview ({len(user_prompt)} chars): {user_prompt[:150]}...")
    
    for attempt in range(max_retries + 1):
        try:
            t_call = time.perf_counter()
            raw_content = _call_llm_raw(system_prompt, user_prompt, provider)
            call_elapsed = time.perf_counter() - t_call
            
            is_error = raw_content.startswith("❌") or raw_content.startswith("⚠️")
            info(f"  Attempt {attempt+1}/{max_retries+1}: LLM call done in {call_elapsed:.1f}s, is_error={is_error}, content_len={len(raw_content)}")
            
            # 检查是否是错误信息
            if is_error:
                log_error(f"  LLM returned error: {raw_content[:300]}")
                raise RuntimeError(raw_content)
            
            t_parse = time.perf_counter()
            data = _extract_json(raw_content)
            parse_elapsed = time.perf_counter() - t_parse
            
            if data is None:
                warning(f"  Attempt {attempt+1}: _extract_json returned None after {parse_elapsed:.1f}s")
                debug(f"  Raw content preview: {raw_content[:500]}")
                if attempt < max_retries:
                    info(f"  → Retrying with format hint...")
                    user_prompt += "\n\n⚠️ 上次回复格式不正确，请务必输出合法的 JSON，不要用 markdown 代码块包裹。"
                    time.sleep(1)
                continue
            
            info(f"  Attempt {attempt+1}: JSON parsed in {parse_elapsed:.1f}s, type={type(data).__name__}, keys={list(data.keys()) if isinstance(data,dict) else 'list'}")
            
            if response_key is None:
                # 返回整个对象
                if isinstance(data, dict):
                    points_count = len(data.get("points_tree", []))
                    cases_count = len(data.get("cases", []))
                    info(f"  ✅ One-shot response: {points_count} modules, {cases_count} cases")
                return data
            
            if isinstance(data, dict) and response_key in data:
                result = data[response_key]
                info(f"  ✅ Extracted '{response_key}': {len(result) if isinstance(result, (list,dict)) else 'scalar'} items")
                return result
            
            if isinstance(data, list):
                info(f"  ✅ Data is list: {len(data)} items")
                return data
            
            warning(f"  Attempt {attempt+1}: response_key='{response_key}' not found, data keys={list(data.keys()) if isinstance(data,dict) else 'N/A'}")
            if attempt < max_retries:
                info(f"  → Retrying with format hint...")
                user_prompt += "\n\n⚠️ 上次回复格式不正确，请务必输出合法的 JSON，不要用 markdown 代码块包裹。"
                time.sleep(1)
                
        except Exception as e:
            elapsed = time.perf_counter() - t_call if 't_call' in dir() else 0
            log_error(f"  Attempt {attempt+1}: Exception: {type(e).__name__}: {str(e)[:200]}")
            if attempt < max_retries:
                info(f"  → Retrying...")
                time.sleep(1)
                continue
            raise e
    
    log_error(f"  All {max_retries+1} attempts failed, returning None")
    return None


def _extract_json(text: str) -> Optional[Dict]:
    """从文本中提取 JSON 对象或数组，带多重容错机制"""
    if not text:
        debug("  _extract_json: empty text")
        return None
    
    original = text
    text = text.strip()
    debug(f"  _extract_json: input_len={len(original)}, starts_with=[{{: {text.startswith('{')}, [: {text.startswith('[')}")
    
    # 移除 markdown 代码块 — 支持多种格式
    import re
    
    # 去除开头 ``` 标记（可能带语言标识）
    text = re.sub(r'^```[a-zA-Z]*\s*\n?', '', text)
    # 去除结尾 ``` 标记
    text = re.sub(r'\n?```\s*$', '', text)
    
    # 如果替换后变空了，恢复原文并尝试其他方式
    if not text.strip():
        text = original.strip()
        debug("  _extract_json: became empty after markdown strip, using original")
    
    # 如果文本不以 { 或 [ 开头，尝试找到 JSON 起始位置
    if not (text.strip().startswith('{') or text.strip().startswith('[')):
        first_brace = text.find('{')
        first_bracket = text.find('[')
        start_idx = -1
        if first_brace != -1 and first_bracket != -1:
            start_idx = min(first_brace, first_bracket)
        elif first_brace != -1:
            start_idx = first_brace
        elif first_bracket != -1:
            start_idx = first_bracket
        
        if start_idx != -1:
            text = text[start_idx:]
            debug(f"  _extract_json: found JSON at offset {start_idx}")
    
    text = text.strip()
    
    # 尝试直接解析
    try:
        result = json.loads(text)
        debug(f"  _extract_json: direct parse SUCCESS")
        return result
    except json.JSONDecodeError as e:
        debug(f"  _extract_json: direct parse FAILED: {e}, pos={e.pos}, around: ...{text[max(0,e.pos-30):e.pos+30]}...")
    
    # 尝试找到 JSON 对象边界（优先用大括号）
    for start_char, end_char in [("{", "}"), ("[", "]")]:
        start = text.find(start_char)
        end = text.rfind(end_char)
        if start != -1 and end != -1 and end > start:
            candidate = text[start:end + 1]
            try:
                result = json.loads(candidate)
                debug(f"  _extract_json: boundary parse SUCCESS ({start_char}..{end_char})")
                return result
            except json.JSONDecodeError as e:
                debug(f"  _extract_json: boundary parse FAILED ({start_char}..{end_char}): {e}, pos={e.pos}, around: ...{candidate[max(0,e.pos-30):e.pos+30]}...")
    
    # 容错处理：尝试修复常见 JSON 格式问题
    
    # 1. 移除尾随逗号（trailing commas）
    if text.startswith("{") or text.startswith("["):
        fixed = re.sub(r',(\s*[}\]])', r'\1', text)
        try:
            result = json.loads(fixed)
            debug(f"  _extract_json: trailing-comma fix SUCCESS")
            return result
        except json.JSONDecodeError:
            pass
    
    # 2. 修复字符串值中的未转义换行符（DeepSeek 常见问题）
    if text.startswith("{") or text.startswith("["):
        try:
            fixed = _fix_unescaped_newlines_in_json(text)
            if fixed != text:
                debug(f"  _extract_json: trying unescaped-newline fix...")
                result = json.loads(fixed)
                debug(f"  _extract_json: unescaped-newline fix SUCCESS!")
                return result
        except json.JSONDecodeError:
            pass
    
    log_error(f"  _extract_json: ALL attempts FAILED for text_len={len(original)}")
    debug(f"  _extract_json: first 500 chars: {original[:500]}")
    return None


def _fix_unescaped_newlines_in_json(text: str) -> str:
    """修复 JSON 字符串值中未转义的真实换行符
    
    DeepSeek 等模型有时会在 JSON 字符串值中输出真实的换行符，
    而非转义的 \\n，这会导致 json.loads 失败。
    此函数尝试修复这种情况。
    """
    result = []
    i = 0
    in_string = False
    escape_next = False
    brace_depth = 0
    
    while i < len(text):
        ch = text[i]
        
        if escape_next:
            result.append(ch)
            escape_next = False
            i += 1
            continue
        
        if ch == '\\':
            result.append(ch)
            escape_next = True
            i += 1
            continue
        
        if ch == '"' and not escape_next:
            in_string = not in_string
            result.append(ch)
            i += 1
            continue
        
        if in_string:
            # 在字符串内部，真实换行符替换为 \\n
            if ch == '\n':
                result.append('\\n')
            elif ch == '\r':
                result.append('\\r')
            elif ch == '\t':
                result.append('\\t')
            else:
                result.append(ch)
        else:
            result.append(ch)
        
        i += 1
    
    return ''.join(result)


def _validate_and_clean_tree(nodes: List[Dict]) -> List[Dict]:
    """验证并清理测试点树结构，确保每个节点有必要的字段"""
    cleaned = []
    for node in nodes:
        if not isinstance(node, dict) or "name" not in node:
            continue
        cleaned_node = {
            "name": node.get("name", "未命名"),
            "description": node.get("description", ""),
            "priority": node.get("priority", "P2"),
            "parent_id": None,
            "children": [],
        }
        # 验证 priority
        if cleaned_node["priority"] not in ("P0", "P1", "P2", "P3"):
            cleaned_node["priority"] = "P2"
        
        children = node.get("children", [])
        if children and isinstance(children, list):
            cleaned_node["children"] = _validate_and_clean_tree(children)
        
        cleaned.append(cleaned_node)
    return cleaned


def _collect_leaf_points(points: List[Dict], path: str = "") -> List[Dict]:
    """收集所有叶子节点"""
    result = []
    for p in points:
        current_path = f"{path}/{p['name']}" if path else p["name"]
        if not p.get("children"):
            p["path"] = current_path
            result.append(p)
        else:
            result.extend(_collect_leaf_points(p["children"], current_path))
    return result


# ============================================================
# 规则引擎回退（当 LLM 不可用时）
# ============================================================

def _rule_based_split(project_name: str, desc: str, prd_context: str) -> List[Dict[str, Any]]:
    """
    规则引擎回退 —— 比原来更智能一些。
    尝试从 PRD 中提取功能模块，然后按测试方法论拆分。
    限制最多 5 个模块以避免过度拆分。
    """
    # 尝试提取功能模块（限制数量）
    modules = _extract_modules_from_prd(prd_context)[:5]
    
    if not modules:
        # 完全无法识别，使用项目名作为唯一模块
        modules = [project_name]
    
    points_tree = []
    for mod in modules:
        mod_points = _build_module_points(mod, prd_context)
        points_tree.append({
            "name": mod,
            "description": f"模块「{mod}」的功能测试",
            "priority": "P1",
            "parent_id": None,
            "children": mod_points,
        })
    
    return points_tree


def _extract_modules_from_prd(prd_context: str) -> List[str]:
    """从 PRD 中提取功能模块名"""
    if not prd_context:
        return []
    
    import re
    found = []
    seen = set()
    
    # 匹配模式：中文模块名 + 功能后缀
    patterns = [
        r'([\u4e00-\u9fa5a-zA-Z]{2,15})(?:列表|管理|页面|功能|模块|配置|设置|中心|清单|详情)',
        r'(?:模块|功能|菜单|页面)[：:]\s*[\u4e00-\u9fa5a-zA-Z]{2,20}',
        r'#+\s*(.{2,20})',
        r'(?:进入|打开|点击)\s*(.{2,15})(?:页面|菜单|模块)',
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, prd_context)
        for m in matches:
            name = m if isinstance(m, str) else m[0]
            name = name.strip().rstrip("列表管理页面功能模块配置设置中心清单详情")
            if len(name) >= 2 and name not in seen:
                seen.add(name)
                found.append(name)
    
    return found[:8]


def _build_module_points(module_name: str, prd_context: str) -> List[Dict[str, Any]]:
    """为一个模块构建测试场景 + 测试点（LLM 不可用时的精简规则引擎）"""
    has_crud = any(kw in prd_context for kw in ["新增", "创建", "添加", "编辑", "修改", "删除", "作废", "终止"])
    has_status = any(kw in prd_context for kw in ["状态", "流转", "发布", "取消", "完成", "进行中"])
    has_auth = any(kw in prd_context for kw in ["权限", "角色", "部门", "数据权限", "仅"])
    
    scenarios = [
        {
            "name": f"{module_name} - 正常业务流程",
            "description": f"验证「{module_name}」的核心正常操作流程",
            "priority": "P0",
            "children": [
                {"name": f"{module_name} - 正常操作完整流程", "description": f"从入口开始执行{module_name}的完整正常流程", "priority": "P0", "children": []},
            ],
        },
        {
            "name": f"{module_name} - 输入校验",
            "description": f"验证「{module_name}」的输入校验规则",
            "priority": "P1",
            "children": [
                {"name": f"{module_name} - 必填项为空提交", "description": "验证不填必填项时的提示", "priority": "P1", "children": []},
                {"name": f"{module_name} - 输入边界值", "description": "输入超出最大长度限制/特殊字符", "priority": "P2", "children": []},
            ],
        },
    ]
    
    if has_status:
        scenarios.append({
            "name": f"{module_name} - 状态流转",
            "description": f"验证「{module_name}」各状态之间的流转",
            "priority": "P1",
            "children": [
                {"name": f"{module_name} - 合法状态流转", "description": "验证所有合法的状态变更路径", "priority": "P1", "children": []},
            ],
        })
    
    if has_auth:
        scenarios.append({
            "name": f"{module_name} - 权限控制",
            "description": f"验证「{module_name}」的权限隔离",
            "priority": "P1",
            "children": [
                {"name": f"{module_name} - 数据权限隔离", "description": "验证不同数据权限范围看到的数据正确", "priority": "P1", "children": []},
            ],
        })
    
    return scenarios


def _rule_based_cases(
    project_name: str, project_desc: str,
    point_name: str, point_desc: str,
    test_types: List[str],
) -> List[Dict[str, Any]]:
    """规则引擎回退用例生成"""
    cases = []
    for t in test_types:
        case = {
            "title": f"{point_name} - {t}测试",
            "description": f"验证{point_desc}的{t}测试",
            "preconditions": "用户已登录且有操作权限",
            "test_steps": json.dumps([
                {"step": 1, "action": f"进入{project_name}相关页面", "expected": "页面正常加载"},
                {"step": 2, "action": f"执行{point_name}相关操作", "expected": "操作正常完成"},
                {"step": 3, "action": "验证操作结果", "expected": "结果符合预期"},
            ], ensure_ascii=False),
            "test_data": "",
            "test_type": t,
            "priority": "P1" if t == "functional" else "P2",
            "severity": "high" if t in ("security", "functional") else "medium",
            "tags": f"{project_name},{t}",
            "expected_result": f"{point_name}功能正常，结果符合预期",
        }
        cases.append(case)
    return cases


def detect_llm_availability() -> str:
    """检测可用的 LLM API 类型"""
    from llm_service import get_config
    cfg = get_config()
    provider = cfg.get("provider", "codebuddy")
    provider_cfg = cfg.get(provider, {})
    api_key = provider_cfg.get("api_key", "") or os.getenv(f"{provider.upper()}_API_KEY", "")
    if api_key:
        return provider
    # 检查另一个
    other = "deepseek" if provider == "codebuddy" else "codebuddy"
    other_cfg = cfg.get(other, {})
    other_key = other_cfg.get("api_key", "") or os.getenv(f"{other.upper()}_API_KEY", "")
    if other_key:
        return other
    return "local"
