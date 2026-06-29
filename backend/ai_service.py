"""
AI 用例生成服务 —— 基于 test-master skill 规范。
流程：PRD → 树形拆分测试点 → 为每个测试点生成用例
"""

import json
import os
from typing import List, Dict, Any, Tuple


def build_local_generation(
    project_name: str,
    project_description: str,
    prd_context: str,
    test_types: List[str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    本地规则引擎生成。
    返回 (test_points_tree, test_cases)
    
    test_points_tree: [{name, description, priority, parent_id, children: [...]}, ...]
    test_cases: [{title, test_point_index, ...}, ...]
    """
    import random

    desc = project_description or project_name
    
    # ================================================================
    # Step 1: 根据 PRD 内容树形拆分为测试点
    # ================================================================
    test_points_tree = _build_test_point_tree(project_name, desc, prd_context)
    
    # ================================================================
    # Step 2: 为每个叶子测试点生成用例
    # ================================================================
    all_cases = []
    
    # 收集所有叶子节点
    leaf_points = _collect_leaf_points(test_points_tree)
    
    for leaf in leaf_points:
        cases_for_point = _generate_cases_for_point(
            project_name, desc, leaf["name"], leaf.get("description", ""), test_types
        )
        for c in cases_for_point:
            c["_point_name"] = leaf["name"]
            c["_point_path"] = leaf.get("path", leaf["name"])
        all_cases.extend(cases_for_point)
    
    return test_points_tree, all_cases


def _build_test_point_tree(project_name: str, desc: str, prd_context: str) -> List[Dict[str, Any]]:
    """
    根据 PRD 内容构建测试点树。
    通用策略：按功能模块 → 子功能 → 具体场景逐级拆分。
    如果 PRD 描述了具体功能，则按功能拆；否则用通用模式。
    """
    points = []
    
    # 分析 PRD 中的关键词，识别功能模块
    prd_lower = prd_context.lower() if prd_context else ""
    combined_text = f"{project_name} {desc} {prd_context}"
    
    # ---- 通用一级测试点分类 ----
    categories = [
        {"name": "页面/界面展示", "desc": "验证页面布局、字段展示、UI元素是否正确", "icon": "ui"},
        {"name": "新增/创建功能", "desc": "验证数据新增、创建流程的各个场景", "icon": "add"},
        {"name": "编辑/修改功能", "desc": "验证数据编辑、修改、更新操作", "icon": "edit"},
        {"name": "删除/作废功能", "desc": "验证数据删除、作废、终止操作", "icon": "delete"},
        {"name": "查询/筛选功能", "desc": "验证列表查询、筛选、搜索功能", "icon": "search"},
        {"name": "详情/查看功能", "desc": "验证详情页数据展示、信息完整性", "icon": "view"},
        {"name": "权限/角色控制", "desc": "验证不同角色的操作权限和数据权限", "icon": "auth"},
        {"name": "数据校验", "desc": "验证输入校验、边界值、格式校验", "icon": "validate"},
        {"name": "异常/边界场景", "desc": "验证异常输入、极端情况、错误处理", "icon": "error"},
        {"name": "联动/交互逻辑", "desc": "验证字段联动、状态流转、跨模块交互", "icon": "link"},
    ]
    
    # 从 PRD 中提取可能的自定义模块名
    custom_modules = _extract_modules_from_prd(prd_context)
    
    # 如果识别到 PRD 中具体的功能模块，用它们作为一级测试点
    if custom_modules:
        for mod in custom_modules:
            sub_points = []
            for cat in categories[:6]:  # 只用前6个通用分类
                sub_points.append({
                    "name": f"{mod} - {cat['name']}",
                    "description": f"针对「{mod}」模块的{cat['name']}场景进行测试",
                    "priority": "P2",
                    "parent_id": None,
                    "children": _generate_leaf_points(mod, cat),
                })
            points.append({
                "name": mod,
                "description": f"模块「{mod}」的测试点",
                "priority": "P1",
                "parent_id": None,
                "children": sub_points,
            })
    else:
        # 通用模式：直接用分类作为一级测试点
        for cat in categories:
            sub_points = _generate_leaf_points(project_name, cat)
            points.append({
                "name": cat["name"],
                "description": f"针对「{project_name}」的{cat['name']}场景进行测试",
                "priority": "P2" if cat["icon"] not in ("add", "delete") else "P1",
                "parent_id": None,
                "children": sub_points,
            })
    
    return points


def _extract_modules_from_prd(prd_context: str) -> List[str]:
    """从 PRD 文本中提取可能的功能模块名"""
    if not prd_context:
        return []
    
    modules = []
    # 匹配常见的模块描述模式
    import re
    
    # 匹配 "X列表"、"X管理"、"X页面"、"X功能" 等
    patterns = [
        r'([\u4e00-\u9fa5a-zA-Z0-9]{2,10})(?:列表|管理|页面|功能|模块|配置|设置)',
        r'(?:菜单|功能|模块)[：:]\s*([\u4e00-\u9fa5a-zA-Z0-9]{2,20})',
    ]
    
    found = set()
    for pattern in patterns:
        matches = re.findall(pattern, prd_context)
        for m in matches:
            name = m if isinstance(m, str) else m[0]
            if len(name) >= 2 and name not in found:
                found.add(name)
                modules.append(name)
    
    return modules[:6]  # 最多6个模块


def _generate_leaf_points(scope_name: str, category: dict) -> List[Dict[str, Any]]:
    """为一级分类生成叶子测试点"""
    leaf_map = {
        "ui": [
            {"name": "页面正常加载", "desc": "验证页面各元素正常渲染", "priority": "P1"},
            {"name": "字段完整性展示", "desc": "验证所有必填/非必填字段正确展示", "priority": "P2"},
            {"name": "响应式/适配", "desc": "验证不同分辨率下的页面展示", "priority": "P3"},
        ],
        "add": [
            {"name": "正常新增", "desc": "验证填写合法数据后成功新增", "priority": "P0"},
            {"name": "必填项为空", "desc": "验证不填必填项时的校验提示", "priority": "P2"},
            {"name": "重复新增", "desc": "验证重复提交相同数据的处理", "priority": "P2"},
        ],
        "edit": [
            {"name": "正常修改", "desc": "验证修改合法数据后成功保存", "priority": "P1"},
            {"name": "修改为无效值", "desc": "验证修改为不合法数据时的处理", "priority": "P2"},
            {"name": "并发修改冲突", "desc": "验证多人同时修改同一数据的处理", "priority": "P3"},
        ],
        "delete": [
            {"name": "正常删除", "desc": "验证删除操作及二次确认", "priority": "P1"},
            {"name": "删除有依赖的数据", "desc": "验证删除被引用数据时的处理", "priority": "P2"},
            {"name": "批量删除", "desc": "验证批量删除功能", "priority": "P2"},
        ],
        "search": [
            {"name": "精确查询", "desc": "验证精确匹配查询条件", "priority": "P1"},
            {"name": "模糊查询", "desc": "验证模糊搜索功能", "priority": "P2"},
            {"name": "组合条件查询", "desc": "验证多条件组合筛选", "priority": "P2"},
            {"name": "查询无结果", "desc": "验证无匹配结果时的提示", "priority": "P3"},
        ],
        "view": [
            {"name": "详情数据正确性", "desc": "验证详情页各字段数据正确", "priority": "P1"},
            {"name": "详情页操作按钮", "desc": "验证详情页的操作按钮权限和功能", "priority": "P2"},
        ],
        "auth": [
            {"name": "无权限访问", "desc": "验证无权限用户访问的拦截", "priority": "P1"},
            {"name": "数据权限隔离", "desc": "验证不同数据权限范围的展示", "priority": "P1"},
            {"name": "操作权限控制", "desc": "验证按钮/菜单按权限显隐", "priority": "P2"},
        ],
        "validate": [
            {"name": "输入长度校验", "desc": "验证输入超长/过短的处理", "priority": "P2"},
            {"name": "特殊字符输入", "desc": "验证输入特殊字符的处理", "priority": "P2"},
            {"name": "数值范围校验", "desc": "验证数值超出范围的提示", "priority": "P3"},
        ],
        "error": [
            {"name": "网络异常处理", "desc": "验证网络中断时的操作处理", "priority": "P2"},
            {"name": "数据不存在", "desc": "验证访问不存在数据时的处理", "priority": "P3"},
            {"name": "服务端异常", "desc": "验证服务端返回错误时的提示", "priority": "P2"},
        ],
        "link": [
            {"name": "状态流转", "desc": "验证各状态之间的流转逻辑", "priority": "P1"},
            {"name": "字段联动", "desc": "验证字段间的联动更新", "priority": "P2"},
            {"name": "跨页面数据传递", "desc": "验证页面间的数据传递正确性", "priority": "P3"},
        ],
    }
    
    items = leaf_map.get(category["icon"], [
        {"name": f"{category['name']} - 正常场景", "desc": f"{scope_name}的{category['name']}正常场景", "priority": "P1"},
        {"name": f"{category['name']} - 异常场景", "desc": f"{scope_name}的{category['name']}异常场景", "priority": "P2"},
    ])
    
    result = []
    for item in items:
        result.append({
            "name": item["name"],
            "description": f"{scope_name} - {item['desc']}",
            "priority": item["priority"],
            "parent_id": None,
            "children": [],
        })
    return result


def _collect_leaf_points(points: List[Dict], path: str = "") -> List[Dict]:
    """收集所有叶子节点（没有 children 的测试点）"""
    result = []
    for p in points:
        current_path = f"{path}/{p['name']}" if path else p["name"]
        if not p.get("children"):
            p["path"] = current_path
            result.append(p)
        else:
            result.extend(_collect_leaf_points(p["children"], current_path))
    return result


def _generate_cases_for_point(
    project_name: str,
    project_desc: str,
    point_name: str,
    point_desc: str,
    test_types: List[str],
) -> List[Dict[str, Any]]:
    """为单个测试点生成测试用例"""
    import random

    cases = []
    
    # 为每种测试类型生成 1-2 条用例
    type_templates = {
        "functional": [
            {"title": f"{point_name} - 正常操作", "desc": f"验证{point_desc}的正常操作流程", "pre": "用户已登录且有操作权限", "steps": [{"step": 1, "action": f"进入{project_name}相关页面", "expected": "页面正常加载"}, {"step": 2, "action": f"执行{point_name}相关操作", "expected": "操作成功完成"}, {"step": 3, "action": "验证操作结果", "expected": "结果符合预期"}], "expected": f"{point_name}功能正常"},
            {"title": f"{point_name} - 输入校验", "desc": f"验证{point_desc}的输入校验逻辑", "pre": "用户已登录", "steps": [{"step": 1, "action": "输入不合法数据", "expected": "显示校验错误提示"}, {"step": 2, "action": "修正为合法数据", "expected": "校验通过"}], "expected": "输入校验正常"},
        ],
        "integration": [
            {"title": f"{point_name} - 集成交互", "desc": f"验证{point_desc}与其他模块的集成", "pre": "关联系统正常运行", "steps": [{"step": 1, "action": f"触发{point_name}的集成操作", "expected": "请求正确发送"}, {"step": 2, "action": "验证数据同步", "expected": "关联数据一致"}], "expected": "集成交互正常"},
        ],
        "e2e": [
            {"title": f"{point_name} - 端到端流程", "desc": f"验证{point_desc}的完整端到端流程", "pre": "用户已登录，环境正常", "steps": [{"step": 1, "action": "从入口开始执行完整流程", "expected": "每个步骤正常"}, {"step": 2, "action": "验证最终状态", "expected": "最终结果符合预期"}], "expected": "端到端流程正常"},
        ],
        "performance": [
            {"title": f"{point_name} - 响应时间", "desc": f"验证{point_desc}的响应时间", "pre": "系统正常负载", "steps": [{"step": 1, "action": f"执行{point_name}操作", "expected": "响应时间 < 3秒"}, {"step": 2, "action": "并发操作", "expected": "系统稳定"}], "expected": "性能满足要求"},
        ],
        "security": [
            {"title": f"{point_name} - 安全防护", "desc": f"验证{point_desc}的安全性", "pre": "用户已登录", "steps": [{"step": 1, "action": "尝试注入攻击", "expected": "输入被安全处理"}, {"step": 2, "action": "尝试越权访问", "expected": "权限控制生效"}], "expected": "安全防护有效"},
        ],
    }

    for t in test_types:
        templates = type_templates.get(t, type_templates["functional"])
        for tmpl in templates[:2]:
            priority = "P1" if t in ("functional", "security") else "P2"
            severity = "high" if t in ("security",) else "medium"
            case = {
                "title": tmpl["title"],
                "description": tmpl["desc"],
                "preconditions": tmpl["pre"],
                "test_steps": json.dumps(tmpl["steps"], ensure_ascii=False),
                "test_data": "",
                "test_type": t,
                "priority": priority,
                "severity": severity,
                "tags": f"{project_name},{t}",
                "expected_result": tmpl["expected"],
            }
            cases.append(case)

    return cases


def detect_llm_availability() -> str:
    """检测可用的 LLM API 类型"""
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "local"
