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
from typing import List, Dict, Any, Tuple, Optional
from llm_service import _call_openai_compatible, get_current_provider, get_config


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
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    生成测试点树 + 用例。
    优先使用 LLM 智能拆分，如果 LLM 不可用则回退到规则引擎。
    支持 progress_callback(stage, current, total, message) 进度回调。
    支持 cancel_event 取消。
    """
    if cancel_event is None:
        cancel_event = threading.Event()

    # Step 1: 尝试 LLM 智能拆分测试点
    if progress_callback:
        progress_callback("parsing", 0, 1, "正在解析文档并拆分测试点...")
    
    points_tree = _llm_split_test_points(project_name, project_description, prd_context)
    
    if cancel_event.is_set():
        raise InterruptedError("任务已取消")
    
    # Step 2: 收集所有叶子测试点
    leaf_points = _collect_leaf_points(points_tree)
    total_points = len(leaf_points)
    
    if total_points == 0:
        return points_tree, []
    
    # Step 3: 用 LLM 批量生成用例（每批 5-8 个测试点）
    batch_size = 6
    all_cases = []
    completed = 0
    
    for batch_start in range(0, total_points, batch_size):
        if cancel_event.is_set():
            raise InterruptedError("任务已取消")
        
        batch = leaf_points[batch_start:batch_start + batch_size]
        batch_end = min(batch_start + batch_size, total_points)
        
        if progress_callback:
            progress_callback("generating", completed, total_points,
                f"正在生成用例 ({completed}/{total_points})...")
        
        # 批量调用 LLM
        cases_for_batch = _llm_generate_cases_batch(
            project_name, project_description, batch, test_types, cancel_event
        )
        
        for case_group in cases_for_batch:
            point_name = case_group.get("_point_name", "")
            cases = case_group.get("_cases", [])
            for c in cases:
                c["_point_name"] = point_name
                c["_point_path"] = point_name
            all_cases.extend(cases)
        
        completed += len(batch)
        
        if progress_callback:
            progress_callback("generating", completed, total_points,
                f"已生成 {len(all_cases)} 条用例 ({completed}/{total_points} 个测试点)")
    
    return points_tree, all_cases


def _llm_generate_cases_batch(
    project_name: str,
    project_description: str,
    batch_points: List[Dict[str, Any]],
    test_types: List[str],
    cancel_event: threading.Event = None,
) -> List[Dict[str, Any]]:
    """
    批量调用 LLM 为多个测试点生成用例。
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
    
    # 回退：逐个用规则引擎
    output = []
    for pt in batch_points:
        if cancel_event and cancel_event.is_set():
            break
        cases = _rule_based_cases(project_name, project_description,
            pt["name"], pt.get("description", ""), test_types)
        output.append({"_point_name": pt["name"], "_cases": cases})
    return output


def _llm_split_test_points(
    project_name: str,
    project_description: str,
    prd_context: str,
) -> List[Dict[str, Any]]:
    """调用 LLM 进行专业的测试点树拆分"""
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
    
    # 回退：使用规则引擎
    return _rule_based_split(project_name, project_description, prd_context)


def _llm_generate_cases(
    project_name: str,
    project_description: str,
    point_name: str,
    point_description: str,
    test_types: List[str],
) -> List[Dict[str, Any]]:
    """调用 LLM 为测试点生成用例"""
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
    
    # 回退：使用规则引擎
    return _rule_based_cases(project_name, project_description, point_name, point_description, test_types)


def _call_openai_with_prompt(
    system_prompt: str,
    user_prompt: str,
    response_key: str,
    max_retries: int = 2,
) -> Optional[List[Dict]]:
    """
    调用 LLM 并解析 JSON 响应中的指定 key。
    带重试机制，解析失败时自动重试。
    """
    import time
    
    # 确定使用的 provider
    provider = get_current_provider()
    
    for attempt in range(max_retries + 1):
        try:
            result = _call_openai_compatible(system_prompt, user_prompt, provider)
            reply = result.get("reply", "")
            
            # 尝试从 reply 中提取 JSON
            data = _extract_json(reply)
            if data and response_key in data:
                return data[response_key]
            
            # 如果 reply 本身就是 JSON 数组
            if isinstance(data, list):
                return data
            
            # 解析失败，如果不是最后一次重试，则修改 prompt 再试
            if attempt < max_retries:
                user_prompt += "\n\n⚠️ 上次回复格式不正确，请务必输出合法的 JSON，不要用 markdown 代码块包裹。"
                time.sleep(1)
                
        except Exception as e:
            if attempt < max_retries:
                time.sleep(1)
                continue
            raise e
    
    return None


def _extract_json(text: str) -> Optional[Dict]:
    """从文本中提取 JSON 对象或数组"""
    if not text:
        return None
    
    text = text.strip()
    
    # 移除 markdown 代码块
    if text.startswith("```"):
        lines = text.split("\n")
        # 去掉首行 ```json 或 ```
        if lines[0].startswith("```"):
            lines = lines[1:]
        # 去掉末行 ```
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    
    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    
    # 尝试找到 JSON 对象
    for start_char, end_char in [("{", "}"), ("[", "]")]:
        start = text.find(start_char)
        end = text.rfind(end_char)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                continue
    
    return None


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
    """
    # 尝试提取功能模块
    modules = _extract_modules_from_prd(prd_context)
    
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
    """为一个模块构建测试场景 + 测试点"""
    # 从 PRD 中分析该模块相关的业务规则
    has_crud = any(kw in prd_context for kw in ["新增", "创建", "添加", "编辑", "修改", "删除", "作废", "终止"])
    has_status = any(kw in prd_context for kw in ["状态", "流转", "发布", "取消", "完成", "进行中"])
    has_auth = any(kw in prd_context for kw in ["权限", "角色", "部门", "数据权限", "仅"])
    has_search = any(kw in prd_context for kw in ["查询", "搜索", "筛选", "多选"])
    
    scenarios = [
        {
            "name": f"{module_name} - 正常业务流程",
            "description": f"验证「{module_name}」的核心正常操作流程",
            "priority": "P0",
            "children": [
                {"name": f"{module_name} - 正常操作完整流程", "description": f"从入口开始执行{module_name}的完整正常流程", "priority": "P0", "children": []},
                {"name": f"{module_name} - 必填项完整填写提交", "description": "所有必填项正确填写后提交", "priority": "P0", "children": []},
            ],
        },
        {
            "name": f"{module_name} - 输入校验与边界值",
            "description": f"验证「{module_name}」的输入校验规则",
            "priority": "P1",
            "children": [
                {"name": f"{module_name} - 必填项为空提交", "description": "验证不填必填项时的提示", "priority": "P1", "children": []},
                {"name": f"{module_name} - 输入超长内容", "description": "输入超出最大长度限制的内容", "priority": "P2", "children": []},
                {"name": f"{module_name} - 输入特殊字符", "description": "输入特殊字符/emoji/脚本标签", "priority": "P2", "children": []},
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
                {"name": f"{module_name} - 非法状态流转拦截", "description": "验证不允许的状态变更被正确拦截", "priority": "P2", "children": []},
            ],
        })
    
    if has_auth:
        scenarios.append({
            "name": f"{module_name} - 权限控制",
            "description": f"验证「{module_name}」的权限隔离",
            "priority": "P1",
            "children": [
                {"name": f"{module_name} - 无权限用户访问", "description": "验证无权限用户无法访问或操作", "priority": "P1", "children": []},
                {"name": f"{module_name} - 数据权限隔离", "description": "验证不同数据权限范围看到的数据正确", "priority": "P1", "children": []},
            ],
        })
    
    scenarios.append({
        "name": f"{module_name} - 异常与容错",
        "description": f"验证「{module_name}」的异常处理",
        "priority": "P2",
        "children": [
            {"name": f"{module_name} - 网络异常处理", "description": "操作过程中断网的处理", "priority": "P3", "children": []},
            {"name": f"{module_name} - 重复提交", "description": "快速重复点击提交按钮", "priority": "P2", "children": []},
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
