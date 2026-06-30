"""API 路由 —— 项目 + 树形测试点 + 用例 CRUD + AI 生成 + 知识库 + 导出"""

import json
import io
import os
import re
import uuid
import enum
import time
import threading
import asyncio
from typing import List, Optional
from datetime import datetime


from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from openpyxl import Workbook

from database import get_db, init_db
from models import Project, TestPoint, TestCase, TestRun, KnowledgeBase, TestType, Priority, Severity, TestCaseStatus, KnowledgeType
from schemas import (
    ProjectCreate, ProjectUpdate, ProjectOut, ProjectSummary,
    TestPointCreate, TestPointUpdate, TestPointOut,
    TestCaseCreate, TestCaseUpdate, TestCaseOut,
    AIGenerateRequest, AIGenerateResponse,
    AIChatRequest, AIChatResponse,
    KnowledgeBaseCreate, KnowledgeBaseUpdate, KnowledgeBaseOut,
    KnowledgeBaseStats,
    TestRunOut, StatsOut, ExportRequest,
)
from ai_service import build_local_generation, detect_llm_availability, get_cancel_event, cancel_task, cleanup_task
from llm_service import chat_with_llm, get_current_provider, get_config, save_config
from logger import info, debug, warning, error as log_error, log_section, log_step, log_timing, log_save_summary

router = APIRouter()

init_db()

# ============================================================
# 测试类型中文映射
# ============================================================
TEST_TYPE_CN = {
    "functional": "功能测试",
    "performance": "性能测试",
    "security": "安全测试",
    "integration": "集成测试",
    "e2e": "端到端测试",
    "usability": "可用性测试",
    "accessibility": "可访问性测试",
    "exploratory": "探索性测试",
}


# ============================================================
# 项目 API
# ============================================================
def _calc_project_stats(project_id: int, db: Session):
    """计算单个项目的汇总统计"""
    cases = db.query(TestCase).filter(TestCase.project_id == project_id).all()
    points = db.query(TestPoint).filter(TestPoint.project_id == project_id).all()
    case_count = len(cases)
    point_count = len(points)
    # 根级测试点数（parent_id 为 NULL）
    root_point_count = sum(1 for p in points if p.parent_id is None)
    # 叶子测试点数（没有子节点的）
    all_point_ids = {p.id for p in points}
    parent_ids = {p.parent_id for p in points if p.parent_id is not None}
    leaf_point_count = sum(1 for p in points if p.id not in parent_ids)
    # 按优先级统计
    by_priority = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    for c in cases:
        pv = c.priority.value if c.priority else "P2"
        if pv in by_priority:
            by_priority[pv] += 1
    # 按状态统计
    by_status = {"draft": 0, "active": 0, "deprecated": 0}
    for c in cases:
        sv = c.status.value if c.status else "draft"
        if sv in by_status:
            by_status[sv] += 1
    # 按类型统计
    by_type = {}
    for c in cases:
        tv = c.test_type.value if c.test_type else "functional"
        by_type[tv] = by_type.get(tv, 0) + 1
    # 完成率（active / total）
    total = case_count if case_count > 0 else 1
    completed_rate = round(by_status.get("active", 0) / total * 100, 1)
    return {
        "case_count": case_count,
        "point_count": point_count,
        "root_point_count": root_point_count,
        "leaf_point_count": leaf_point_count,
        "by_priority": by_priority,
        "by_status": by_status,
        "by_type": by_type,
        "completed_rate": completed_rate,
    }


@router.get("/projects", response_model=List[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.id.desc()).all()
    result = []
    for p in projects:
        stats = _calc_project_stats(p.id, db)
        result.append(ProjectOut(
            id=p.id, name=p.name, description=p.description or "",
            tick=p.tick or "", test_start_date=p.test_start_date or "",
            release_date=p.release_date or "", version=p.version or "",
            owner=p.owner or "", status=p.status or "active",
            created_at=p.created_at, updated_at=p.updated_at,
            test_case_count=stats["case_count"], test_point_count=stats["point_count"],
            root_point_count=stats["root_point_count"],
            leaf_point_count=stats["leaf_point_count"],
            by_priority=stats["by_priority"],
            by_status=stats["by_status"],
            by_type=stats["by_type"],
            completed_rate=stats["completed_rate"],
        ))
    return result


@router.get("/projects/summary", response_model=List[ProjectSummary])
def list_projects_summary(db: Session = Depends(get_db)):
    """项目概览汇总列表（用于用例管理-项目概览页）"""
    projects = db.query(Project).order_by(Project.id.desc()).all()
    result = []
    for p in projects:
        stats = _calc_project_stats(p.id, db)
        result.append(ProjectSummary(
            id=p.id, name=p.name, description=p.description or "",
            version=p.version or "", owner=p.owner or "",
            status=p.status or "active",
            created_at=p.created_at, updated_at=p.updated_at,
            test_case_count=stats["case_count"],
            test_point_count=stats["point_count"],
            root_point_count=stats["root_point_count"],
            leaf_point_count=stats["leaf_point_count"],
            by_priority=stats["by_priority"],
            by_status=stats["by_status"],
            by_type=stats["by_type"],
            completed_rate=stats["completed_rate"],
        ))
    return result


@router.post("/projects", response_model=ProjectOut)
def create_project(data: ProjectCreate, db: Session = Depends(get_db)):
    existing = db.query(Project).filter(Project.name == data.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="项目名称已存在")
    project = Project(
        name=data.name, description=data.description,
        tick=data.tick, test_start_date=data.test_start_date,
        release_date=data.release_date, version=data.version,
        owner=data.owner, status=data.status or "active",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectOut(
        id=project.id, name=project.name, description=project.description or "",
        tick=project.tick or "", test_start_date=project.test_start_date or "",
        release_date=project.release_date or "", version=project.version or "",
        owner=project.owner or "", status=project.status or "active",
        created_at=project.created_at, updated_at=project.updated_at,
        test_case_count=0, test_point_count=0,
        root_point_count=0, leaf_point_count=0,
        by_priority={"P0": 0, "P1": 0, "P2": 0, "P3": 0},
        by_status={"draft": 0, "active": 0, "deprecated": 0},
        by_type={}, completed_rate=0.0,
    )


@router.put("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, data: ProjectUpdate, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    if data.name and data.name != project.name:
        existing = db.query(Project).filter(Project.name == data.name).first()
        if existing:
            raise HTTPException(status_code=400, detail="项目名称已存在")
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        setattr(project, k, v)
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(project)
    stats = _calc_project_stats(project.id, db)
    return ProjectOut(
        id=project.id, name=project.name, description=project.description or "",
        tick=project.tick or "", test_start_date=project.test_start_date or "",
        release_date=project.release_date or "", version=project.version or "",
        owner=project.owner or "", status=project.status or "active",
        created_at=project.created_at, updated_at=project.updated_at,
        test_case_count=stats["case_count"], test_point_count=stats["point_count"],
        root_point_count=stats["root_point_count"],
        leaf_point_count=stats["leaf_point_count"],
        by_priority=stats["by_priority"],
        by_status=stats["by_status"],
        by_type=stats["by_type"],
        completed_rate=stats["completed_rate"],
    )


@router.delete("/projects/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    db.delete(project)
    db.commit()
    return {"ok": True}


# ============================================================
# 测试点 API（树形）
# ============================================================
def _get_project_prd_modules(project_id: int, db: Session) -> str:
    """获取项目关联的知识库PRD功能模块摘要"""
    entries = db.query(KnowledgeBase).filter(
        KnowledgeBase.project_id == project_id
    ).order_by(KnowledgeBase.id.desc()).limit(3).all()
    modules_list = []
    for e in entries:
        try:
            mods = json.loads(e.extracted_modules or "[]")
            for m in mods:
                if m not in modules_list:
                    modules_list.append(m)
        except Exception:
            pass
    return ", ".join(modules_list[:8]) if modules_list else ""


def _build_point_tree(points, db):
    """将扁平测试点列表构建为树形结构"""
    point_map = {}
    roots = []
    # 按project_id缓存prd_modules
    prd_cache = {}
    for p in points:
        module_name = p.project.name if p.project else ""
        case_count = db.query(TestCase).filter(TestCase.test_point_id == p.id).count()
        if p.project_id not in prd_cache:
            prd_cache[p.project_id] = _get_project_prd_modules(p.project_id, db)
        node = TestPointOut(
            id=p.id, project_id=p.project_id, parent_id=p.parent_id,
            name=p.name, description=p.description or "",
            priority=p.priority.value if p.priority else "P2",
            status=p.status or "draft", tags=p.tags or "",
            sort_order=p.sort_order or 0,
            created_at=p.created_at, updated_at=p.updated_at,
            project_name=module_name, test_case_count=case_count,
            children=[], prd_modules=prd_cache[p.project_id],
        )
        point_map[p.id] = node

    for p in points:
        node = point_map[p.id]
        if p.parent_id and p.parent_id in point_map:
            point_map[p.parent_id].children.append(node)
        else:
            roots.append(node)

    return roots


@router.get("/test-points", response_model=List[TestPointOut])
def list_test_points(
    project_id: Optional[int] = Query(None),
    parent_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    tree: bool = Query(False, description="是否返回树形结构"),
    db: Session = Depends(get_db),
):
    q = db.query(TestPoint)
    if project_id:
        q = q.filter(TestPoint.project_id == project_id)
    if parent_id is not None:
        q = q.filter(TestPoint.parent_id == parent_id)
    if search:
        q = q.filter(TestPoint.name.contains(search))
    points = q.order_by(TestPoint.sort_order, TestPoint.id.desc()).all()

    if tree and project_id:
        return _build_point_tree(points, db)

    result = []
    prd_cache = {}
    for p in points:
        module_name = p.project.name if p.project else ""
        case_count = db.query(TestCase).filter(TestCase.test_point_id == p.id).count()
        if p.project_id not in prd_cache:
            prd_cache[p.project_id] = _get_project_prd_modules(p.project_id, db)
        result.append(TestPointOut(
            id=p.id, project_id=p.project_id, parent_id=p.parent_id,
            name=p.name, description=p.description or "",
            priority=p.priority.value if p.priority else "P2",
            status=p.status or "draft", tags=p.tags or "",
            sort_order=p.sort_order or 0,
            created_at=p.created_at, updated_at=p.updated_at,
            project_name=module_name, test_case_count=case_count,
            children=[], prd_modules=prd_cache[p.project_id],
        ))
    return result


@router.post("/test-points", response_model=TestPointOut)
def create_test_point(data: TestPointCreate, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == data.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    if data.parent_id:
        parent = db.query(TestPoint).filter(TestPoint.id == data.parent_id).first()
        if not parent:
            raise HTTPException(status_code=404, detail="父测试点不存在")

    max_order = db.query(TestPoint).filter(
        TestPoint.project_id == data.project_id,
        TestPoint.parent_id == data.parent_id,
    ).count()

    point = TestPoint(
        project_id=data.project_id, parent_id=data.parent_id,
        name=data.name, description=data.description,
        priority=Priority(data.priority),
        tags=data.tags, sort_order=max_order,
    )
    db.add(point)
    db.commit()
    db.refresh(point)
    project_name = point.project.name if point.project else ""
    prd_modules = _get_project_prd_modules(data.project_id, db)
    return TestPointOut(
        id=point.id, project_id=point.project_id, parent_id=point.parent_id,
        name=point.name, description=point.description or "",
        priority=point.priority.value if point.priority else "P2",
        status=point.status or "draft", tags=point.tags or "",
        sort_order=point.sort_order or 0,
        created_at=point.created_at, updated_at=point.updated_at,
        project_name=project_name, test_case_count=0,
        children=[], prd_modules=prd_modules,
    )


@router.put("/test-points/{point_id}", response_model=TestPointOut)
def update_test_point(point_id: int, data: TestPointUpdate, db: Session = Depends(get_db)):
    point = db.query(TestPoint).filter(TestPoint.id == point_id).first()
    if not point:
        raise HTTPException(status_code=404, detail="测试点不存在")
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        if k == "priority" and v:
            v = Priority(v)
        setattr(point, k, v)
    point.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(point)
    project_name = point.project.name if point.project else ""
    case_count = db.query(TestCase).filter(TestCase.test_point_id == point.id).count()
    prd_modules = _get_project_prd_modules(point.project_id, db)
    return TestPointOut(
        id=point.id, project_id=point.project_id, parent_id=point.parent_id,
        name=point.name, description=point.description or "",
        priority=point.priority.value if point.priority else "P2",
        status=point.status or "draft", tags=point.tags or "",
        sort_order=point.sort_order or 0,
        created_at=point.created_at, updated_at=point.updated_at,
        project_name=project_name, test_case_count=case_count,
        children=[], prd_modules=prd_modules,
    )


@router.delete("/test-points/{point_id}")
def delete_test_point(point_id: int, db: Session = Depends(get_db)):
    point = db.query(TestPoint).filter(TestPoint.id == point_id).first()
    if not point:
        raise HTTPException(status_code=404, detail="测试点不存在")
    db.delete(point)
    db.commit()
    return {"ok": True}


# ============================================================
# 测试用例 CRUD API
# ============================================================
@router.get("/cases", response_model=List[TestCaseOut])
def list_cases(
    project_id: Optional[int] = Query(None),
    test_point_id: Optional[int] = Query(None),
    test_type: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(TestCase)
    if project_id:
        q = q.filter(TestCase.project_id == project_id)
    if test_point_id:
        q = q.filter(TestCase.test_point_id == test_point_id)
    if test_type:
        q = q.filter(TestCase.test_type == test_type)
    if priority:
        q = q.filter(TestCase.priority == priority)
    if status:
        q = q.filter(TestCase.status == status)
    if search:
        q = q.filter(TestCase.title.contains(search))
    cases = q.order_by(TestCase.id.desc()).all()
    result = []
    prd_cache = {}
    for c in cases:
        project_name = c.project.name if c.project else ""
        test_point_name = c.test_point.name if c.test_point else ""
        if c.project_id not in prd_cache:
            prd_cache[c.project_id] = _get_project_prd_modules(c.project_id, db)
        result.append(TestCaseOut(
            id=c.id, project_id=c.project_id, test_point_id=c.test_point_id,
            title=c.title,
            description=c.description or "", preconditions=c.preconditions or "",
            test_steps=c.test_steps or "[]", test_data=c.test_data or "",
            test_type=c.test_type.value if c.test_type else "functional",
            priority=c.priority.value if c.priority else "P2",
            severity=c.severity.value if c.severity else "medium",
            status=c.status.value if c.status else "draft",
            tags=c.tags or "", author=c.author or "",
            expected_result=c.expected_result or "", actual_result=c.actual_result or "",
            notes=c.notes or "", created_at=c.created_at, updated_at=c.updated_at,
            project_name=project_name, test_point_name=test_point_name,
            prd_modules=prd_cache[c.project_id],
        ))
    return result


@router.get("/cases/{case_id}", response_model=TestCaseOut)
def get_case(case_id: int, db: Session = Depends(get_db)):
    c = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="用例不存在")
    project_name = c.project.name if c.project else ""
    test_point_name = c.test_point.name if c.test_point else ""
    prd_modules = _get_project_prd_modules(c.project_id, db)
    return TestCaseOut(
        id=c.id, project_id=c.project_id, test_point_id=c.test_point_id,
        title=c.title,
        description=c.description or "", preconditions=c.preconditions or "",
        test_steps=c.test_steps or "[]", test_data=c.test_data or "",
        test_type=c.test_type.value if c.test_type else "functional",
        priority=c.priority.value if c.priority else "P2",
        severity=c.severity.value if c.severity else "medium",
        status=c.status.value if c.status else "draft",
        tags=c.tags or "", author=c.author or "",
        expected_result=c.expected_result or "", actual_result=c.actual_result or "",
        notes=c.notes or "", created_at=c.created_at, updated_at=c.updated_at,
        project_name=project_name, test_point_name=test_point_name,
        prd_modules=prd_modules,
    )


@router.post("/cases", response_model=TestCaseOut)
def create_case(data: TestCaseCreate, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == data.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    if data.test_point_id:
        point = db.query(TestPoint).filter(TestPoint.id == data.test_point_id).first()
        if not point:
            raise HTTPException(status_code=404, detail="测试点不存在")
    case = TestCase(
        project_id=data.project_id, test_point_id=data.test_point_id,
        title=data.title,
        description=data.description, preconditions=data.preconditions,
        test_steps=data.test_steps, test_data=data.test_data,
        test_type=TestType(data.test_type), priority=Priority(data.priority),
        severity=Severity(data.severity), status=TestCaseStatus(data.status),
        tags=data.tags, author=data.author,
        expected_result=data.expected_result, actual_result=data.actual_result,
        notes=data.notes,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    project_name = case.project.name if case.project else ""
    test_point_name = case.test_point.name if case.test_point else ""
    prd_modules = _get_project_prd_modules(case.project_id, db)
    return TestCaseOut(
        id=case.id, project_id=case.project_id, test_point_id=case.test_point_id,
        title=case.title,
        description=case.description or "", preconditions=case.preconditions or "",
        test_steps=case.test_steps or "[]", test_data=case.test_data or "",
        test_type=case.test_type.value if case.test_type else "functional",
        priority=case.priority.value if case.priority else "P2",
        severity=case.severity.value if case.severity else "medium",
        status=case.status.value if case.status else "draft",
        tags=case.tags or "", author=case.author or "",
        expected_result=case.expected_result or "", actual_result=case.actual_result or "",
        notes=case.notes or "", created_at=case.created_at, updated_at=case.updated_at,
        project_name=project_name, test_point_name=test_point_name,
        prd_modules=prd_modules,
    )


@router.put("/cases/{case_id}", response_model=TestCaseOut)
def update_case(case_id: int, data: TestCaseUpdate, db: Session = Depends(get_db)):
    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        if k == "test_type" and v:
            v = TestType(v)
        elif k == "priority" and v:
            v = Priority(v)
        elif k == "severity" and v:
            v = Severity(v)
        elif k == "status" and v:
            v = TestCaseStatus(v)
        setattr(case, k, v)
    case.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(case)
    project_name = case.project.name if case.project else ""
    test_point_name = case.test_point.name if case.test_point else ""
    prd_modules = _get_project_prd_modules(case.project_id, db)
    return TestCaseOut(
        id=case.id, project_id=case.project_id, test_point_id=case.test_point_id,
        title=case.title,
        description=case.description or "", preconditions=case.preconditions or "",
        test_steps=case.test_steps or "[]", test_data=case.test_data or "",
        test_type=case.test_type.value if case.test_type else "functional",
        priority=case.priority.value if case.priority else "P2",
        severity=case.severity.value if case.severity else "medium",
        status=case.status.value if case.status else "draft",
        tags=case.tags or "", author=case.author or "",
        expected_result=case.expected_result or "", actual_result=case.actual_result or "",
        notes=case.notes or "", created_at=case.created_at, updated_at=case.updated_at,
        project_name=project_name, test_point_name=test_point_name,
        prd_modules=prd_modules,
    )


@router.delete("/cases/{case_id}")
def delete_case(case_id: int, db: Session = Depends(get_db)):
    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    db.delete(case)
    db.commit()
    return {"ok": True}


@router.post("/cases/batch-delete")
def batch_delete_cases(ids: List[int], db: Session = Depends(get_db)):
    db.query(TestCase).filter(TestCase.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return {"ok": True, "deleted": len(ids)}


# ============================================================
# AI 生成 API（树形拆分测试点 + 生成用例）
# ============================================================
@router.post("/ai/generate", response_model=AIGenerateResponse)
def ai_generate_cases(data: AIGenerateRequest, db: Session = Depends(get_db)):
    # 查找或创建项目
    project = db.query(Project).filter(Project.name == data.project_name).first()
    if not project:
        project = Project(name=data.project_name, description=data.project_description, status="active")
        db.add(project)
        db.commit()
        db.refresh(project)

    # Step 1: 生成树形测试点 + 用例（根据 use_local_engine 决定是否允许回退到本地规则引擎）
    points_tree, generated_cases = build_local_generation(
        project_name=data.project_name,
        project_description=data.project_description,
        prd_context=data.prd_context,
        test_types=data.test_types,
        use_local_engine=data.use_local_engine,
    )

    # Step 2: 保存树形测试点到数据库
    created_points = []
    _save_point_tree(db, project.id, points_tree, None, created_points)

    # Step 3: 保存用例到数据库（关联叶子测试点）
    created_cases = []
    # 构建 name -> id 的映射
    point_name_to_id = {p["name"]: p["id"] for p in created_points}
    # 也按完整路径匹配
    for c in generated_cases:
        point_name = c.get("_point_name", "")
        point_id = None
        if point_name in point_name_to_id:
            point_id = point_name_to_id[point_name]

        case = TestCase(
            project_id=project.id,
            test_point_id=point_id,
            title=c["title"],
            description=c.get("description", ""),
            preconditions=c.get("preconditions", ""),
            test_steps=c.get("test_steps", "[]"),
            test_data=c.get("test_data", ""),
            test_type=TestType(c.get("test_type", "functional")),
            priority=Priority(c.get("priority", "P2")),
            severity=Severity(c.get("severity", "medium")),
            tags=c.get("tags", ""),
            author="AI",
            expected_result=c.get("expected_result", ""),
        )
        db.add(case)
        db.flush()
        created_cases.append(case)

    db.commit()
    for c in created_cases:
        db.refresh(c)

    # Step 4: 构建返回值
    result_points = _build_point_tree(
        db.query(TestPoint).filter(TestPoint.project_id == project.id)
        .order_by(TestPoint.sort_order, TestPoint.id).all(),
        db
    )

    result_cases = []
    for c in created_cases:
        test_point_name = c.test_point.name if c.test_point else ""
        result_cases.append(TestCaseOut(
            id=c.id, project_id=c.project_id, test_point_id=c.test_point_id,
            title=c.title,
            description=c.description or "", preconditions=c.preconditions or "",
            test_steps=c.test_steps or "[]", test_data=c.test_data or "",
            test_type=c.test_type.value if c.test_type else "functional",
            priority=c.priority.value if c.priority else "P2",
            severity=c.severity.value if c.severity else "medium",
            status="draft", tags=c.tags or "", author="AI",
            expected_result=c.expected_result or "", actual_result="",
            notes="", created_at=c.created_at, updated_at=c.updated_at,
            project_name=data.project_name, test_point_name=test_point_name,
        ))

    # 反查：找出PRD中未生成用例的模块
    uncovered = _find_uncovered_modules(data.prd_context, points_tree, generated_cases)

    return AIGenerateResponse(
        project_id=project.id, points=result_points, cases=result_cases,
        uncovered_modules=uncovered,
    )


def _find_uncovered_modules(prd_context: str, points_tree: list, generated_cases: list) -> list:
    """反查PRD中哪些功能模块没有生成用例"""
    # 从PRD中提取功能模块
    prd_modules = set(extract_modules_from_content(prd_context))
    if not prd_modules:
        return []

    # 从生成的测试点和用例中提取已覆盖的模块名称
    covered = set()

    def extract_point_names(nodes):
        for n in nodes:
            name = n.get("name", "")
            # 尝试从测试点名称中匹配模块名
            for mod in prd_modules:
                if mod in name:
                    covered.add(mod)
            children = n.get("children", [])
            if children:
                extract_point_names(children)

    extract_point_names(points_tree)

    # 也从用例标题中匹配
    for c in generated_cases:
        title = c.get("title", "")
        for mod in prd_modules:
            if mod in title:
                covered.add(mod)

    uncovered = sorted(prd_modules - covered)
    return uncovered


@router.post("/ai/generate-from-doc-stream")
async def ai_generate_from_doc_stream(
    files: List[UploadFile] = File(...),
    project_name: str = Form(...),
    project_description: str = Form(""),
    test_types: str = Form("functional"),
    use_local_engine: bool = Form(False),
    db: Session = Depends(get_db),
):
    """
    SSE 流式返回：上传多个 Word/PDF → 解析 → LLM 拆分测试点 → 批量生成用例。
    支持实时进度推送和取消。
    """
    if not files or all(not f.filename for f in files):
        raise HTTPException(status_code=400, detail="未选择文件")

    task_id = str(uuid.uuid4())
    cancel_event = get_cancel_event(task_id)
    
    log_section(f"SSE REQUEST START: task_id={task_id}")
    info(f"  Project: {project_name}, files: {[f.filename for f in files if f.filename]}, local_engine={use_local_engine}")

    async def event_stream():
        t_request_start = time.perf_counter()
        # 绑定到当前事件循环，确保线程内的进度回调能正确入队
        loop = asyncio.get_running_loop()
        progress_queue = asyncio.Queue()

        try:
            # Step 1: 解析文档
            log_step("Step 1: Parse documents")
            t_parse = time.perf_counter()
            yield _sse("status", {"stage": "parsing", "message": "正在读取并解析文档...", "task_id": task_id})
            all_content_parts = []
            file_names = []
            parse_errors = []
            for file in files:
                if not file.filename:
                    continue
                try:
                    file_bytes = await file.read()
                    doc_content = parse_document(file_bytes, file.filename)
                    if doc_content.strip():
                        all_content_parts.append(f"# 文档: {file.filename}\n\n{doc_content}")
                        file_names.append(file.filename)
                    else:
                        parse_errors.append(f"{file.filename}: 内容为空")
                except Exception as e:
                    parse_errors.append(f"{file.filename}: 解析失败 - {str(e)}")

            if not all_content_parts:
                log_error(f"  All files empty or unparseable: {parse_errors}")
                yield _sse("error", {"message": "所有文件内容均为空或无法解析: " + "; ".join(parse_errors)})
                return

            prd_context = "\n\n---\n\n".join(all_content_parts)
            log_timing("Document parsing", time.perf_counter() - t_parse, f"{len(file_names)} files, {len(prd_context)} chars")
            
            yield _sse("status", {
                "stage": "parsing", "message": f"文档解析完成，共 {len(file_names)} 个文件，{len(prd_context)} 字符",
                "task_id": task_id,
                "detail": {"files": file_names, "charCount": len(prd_context)}
            })

            if cancel_event.is_set():
                warning("  Task cancelled after parsing")
                yield _sse("cancelled", {"message": "任务已取消"})
                return

            # Step 2: 拆分测试点
            log_step("Step 2: AI Generation (LLM)")
            t_gen = time.perf_counter()
            types_list = [t.strip() for t in test_types.split(",") if t.strip()]
            if not types_list:
                types_list = ["functional"]

            def _put_progress(payload):
                try:
                    loop.call_soon_threadsafe(progress_queue.put_nowait, payload)
                except Exception:
                    pass

            def run_generation():
                try:
                    def cb(stage, current, total, msg):
                        _put_progress({"stage": stage, "current": current, "total": total, "message": msg})

                    points_tree, generated_cases = build_local_generation(
                        project_name=project_name,
                        project_description=project_description,
                        prd_context=prd_context,
                        test_types=types_list,
                        progress_callback=cb,
                        cancel_event=cancel_event,
                        use_local_engine=use_local_engine,
                    )
                    _put_progress({"done": True, "points_tree": points_tree, "generated_cases": generated_cases})
                except InterruptedError:
                    _put_progress({"cancelled": True})
                except Exception as e:
                    log_error(f"  Generation thread exception: {type(e).__name__}: {e}")
                    _put_progress({"error": str(e)})

            gen_thread = threading.Thread(target=run_generation, daemon=True)
            gen_thread.start()

            # 读取进度
            points_tree = None
            generated_cases = None
            last_heartbeat = time.perf_counter()
            while True:
                try:
                    msg = await asyncio.wait_for(progress_queue.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    if cancel_event.is_set():
                        yield _sse("cancelled", {"message": "任务已取消"})
                        gen_thread.join(timeout=5)
                        return
                    # 每 5 秒发送一次心跳，防止浏览器/代理因长时间无数据而断开 SSE
                    if time.perf_counter() - last_heartbeat >= 5:
                        yield ":heartbeat\n\n"
                        last_heartbeat = time.perf_counter()
                    continue

                last_heartbeat = time.perf_counter()
                if msg.get("cancelled"):
                    warning("  Generation cancelled by user")
                    yield _sse("cancelled", {"message": "任务已取消"})
                    gen_thread.join(timeout=5)
                    return
                if msg.get("error"):
                    log_error(f"  Generation error: {msg['error']}")
                    yield _sse("error", {"message": f"生成失败: {msg['error']}"})
                    gen_thread.join(timeout=5)
                    return
                if msg.get("done"):
                    points_tree = msg["points_tree"]
                    generated_cases = msg["generated_cases"]
                    log_timing("AI Generation total", time.perf_counter() - t_gen, f"points={_count_tree_nodes(points_tree)}, cases={len(generated_cases)}")
                    break

                # 进度消息
                yield _sse("progress", {
                    "stage": msg["stage"],
                    "current": msg["current"],
                    "total": msg["total"],
                    "message": msg["message"],
                    "task_id": task_id,
                })

            gen_thread.join(timeout=10)


            if cancel_event.is_set():
                yield _sse("cancelled", {"message": "任务已取消"})
                return

            # Step 3: 查找或创建项目
            log_step("Step 3: Find/Create project")
            t_save = time.perf_counter()
            try:
                project = db.query(Project).filter(Project.name == project_name).first()
                if not project:
                    project = Project(name=project_name, description=project_description, status="active")
                    db.add(project)
                    db.commit()
                    db.refresh(project)
                    info(f"  Created new project: id={project.id}, name={project_name}")
                else:
                    info(f"  Using existing project: id={project.id}, name={project_name}")
            except Exception as e:
                db.rollback()
                log_error(f"  Create/query project FAILED: {e}")
                raise

            yield _sse("status", {"stage": "saving", "message": "正在保存测试点和用例...", "task_id": task_id})

            # Step 4: 保存测试点
            log_step("Step 4: Save test points")
            t_points = time.perf_counter()
            try:
                created_points = []
                _save_point_tree(db, project.id, points_tree, None, created_points)
                db.commit()
                log_timing("Save test points", time.perf_counter() - t_points, f"{len(created_points)} points")
            except Exception as e:
                db.rollback()
                log_error(f"  Save test points FAILED: {e}")
                raise

            yield _sse("progress", {"stage": "saving", "current": 1, "total": 3, "message": f"已保存 {len(created_points)} 个测试点，正在保存用例...", "task_id": task_id})

            # Step 5: 保存用例
            log_step(f"Step 5: Save {len(generated_cases)} test cases")
            t_cases = time.perf_counter()
            try:
                created_cases = []
                point_name_to_id = {p["name"]: p["id"] for p in created_points}
                total_cases = len(generated_cases)
                for idx, c in enumerate(generated_cases):
                    point_name = c.get("_point_name", "")
                    point_id = point_name_to_id.get(point_name)

                    # 字段标准化
                    title = _trunc_str(c.get("title", "未命名用例"), max_len=200)
                    description = _trunc_str(c.get("description", ""), max_len=5000)
                    preconditions = _trunc_str(c.get("preconditions", ""), max_len=5000)
                    test_steps = _safe_json_str(c.get("test_steps", "[]"), max_len=5000)
                    test_data = _trunc_str(c.get("test_data", ""), max_len=2000)
                    expected_result = _trunc_str(c.get("expected_result", ""), max_len=5000)
                    tags = _trunc_str(c.get("tags", ""), max_len=500)

                    try:
                        test_type = TestType(c.get("test_type", "functional"))
                    except Exception:
                        test_type = TestType.FUNCTIONAL
                    try:
                        priority = Priority(c.get("priority", "P2"))
                    except Exception:
                        priority = Priority.P2
                    try:
                        severity = Severity(c.get("severity", "medium"))
                    except Exception:
                        severity = Severity.MEDIUM

                    case = TestCase(
                        project_id=project.id, test_point_id=point_id,
                        title=title,
                        description=description,
                        preconditions=preconditions,
                        test_steps=test_steps,
                        test_data=test_data,
                        test_type=test_type,
                        priority=priority,
                        severity=severity,
                        tags=tags, author="AI",
                        expected_result=expected_result,
                    )
                    db.add(case)
                    created_cases.append(case)

                    # 每 50 条发送一次进度，避免前端长时间无反馈
                    if (idx + 1) % 50 == 0:
                        yield _sse("progress", {"stage": "saving", "current": idx + 1, "total": total_cases, "message": f"正在保存用例 ({idx + 1}/{total_cases})...", "task_id": task_id})

                db.commit()
                log_timing("Save test cases", time.perf_counter() - t_cases, f"{len(created_cases)} cases")
            except Exception as e:
                db.rollback()
                log_error(f"  Save test cases FAILED: {e}")
                raise

            yield _sse("progress", {"stage": "saving", "current": 2, "total": 3, "message": f"已保存 {len(created_cases)} 条用例，正在汇总到知识库...", "task_id": task_id})

            # Step 6: 汇总到知识库
            log_step("Step 6: Knowledge base summary")
            t_kb = time.perf_counter()
            try:
                modules = extract_modules_from_content(prd_context)
                tables = extract_tables_from_content(prd_context)
                summary = build_kb_summary(project_name, len(created_points), len(created_cases), modules, prd_context)

                kb_entry = KnowledgeBase(
                    project_id=project.id,
                    title=f"{project_name} - 用例生成记录",
                    knowledge_type=KnowledgeType.BUSINESS,
                    source_type="ai_summary",
                    source_filename=", ".join(file_names),
                    raw_content=prd_context,
                    summary=summary,
                    extracted_modules=json.dumps(modules, ensure_ascii=False),
                    extracted_tables=json.dumps(tables[:5], ensure_ascii=False),
                    key_points=json.dumps([], ensure_ascii=False),
                    case_count=len(created_cases),
                    point_count=len(created_points),
                    quality_score=70,
                    structure_level="tagged" if modules else "text",
                    completeness=min(len(prd_context) // 500, 100),
                    version="v1.0",
                    tags="AI生成," + project_name,
                )
                db.add(kb_entry)
                db.commit()
                db.refresh(kb_entry)
                log_timing("Knowledge base summary", time.perf_counter() - t_kb)
            except Exception as e:
                db.rollback()
                log_error(f"  Knowledge base summary FAILED: {e}")
                # 知识库失败不阻断主流程，继续返回已保存的用例
                kb_entry = None

            # Step 7: 构建返回结果
            result_points = _build_point_tree(
                db.query(TestPoint).filter(TestPoint.project_id == project.id)
                .order_by(TestPoint.sort_order, TestPoint.id).all(), db
            )
            result_cases = []
            for c in created_cases:
                test_point_name = c.test_point.name if c.test_point else ""
                result_cases.append({
                    "id": c.id, "project_id": c.project_id, "test_point_id": c.test_point_id,
                    "title": c.title,
                    "description": c.description or "", "preconditions": c.preconditions or "",
                    "test_steps": c.test_steps or "[]", "test_data": c.test_data or "",
                    "test_type": c.test_type.value if c.test_type else "functional",
                    "priority": c.priority.value if c.priority else "P2",
                    "severity": c.severity.value if c.severity else "medium",
                    "status": "draft", "tags": c.tags or "", "author": "AI",
                    "expected_result": c.expected_result or "", "actual_result": "",
                    "notes": "", "created_at": str(c.created_at), "updated_at": str(c.updated_at),
                    "project_name": project_name, "test_point_name": test_point_name,
                })

            uncovered = _find_uncovered_modules(prd_context, points_tree, generated_cases)

            total_elapsed = time.perf_counter() - t_request_start
            log_save_summary(len(created_points), len(created_cases), total_elapsed)
            info(f"  ✅ SSE DONE: project_id={project.id}, points={len(created_points)}, cases={len(created_cases)}, total_time={total_elapsed:.1f}s")
            log_section(f"SSE REQUEST COMPLETE: task_id={task_id} ({total_elapsed:.1f}s)")

            yield _sse("done", {
                "project_id": project.id,
                "points": _serialize_points(result_points),
                "cases": result_cases,
                "uncovered_modules": uncovered,
                "stats": {
                    "point_count": len(created_points),
                    "case_count": len(created_cases),
                    "file_count": len(file_names),
                }
            })

        except Exception as e:
            total_elapsed = time.perf_counter() - t_request_start
            log_error(f"  ❌ SSE ERROR after {total_elapsed:.1f}s: {type(e).__name__}: {e}")
            import traceback
            debug(f"  Traceback: {traceback.format_exc()}")
            yield _sse("error", {"message": f"生成失败: {str(e)}"})
        finally:
            cleanup_task(task_id)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@router.post("/ai/cancel/{task_id}")
def ai_cancel(task_id: str):
    """取消正在进行的 AI 生成任务"""
    cancel_task(task_id)
    return {"success": True, "message": "已发送取消信号"}


def _sse(event: str, data: dict) -> str:
    def _default(obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, enum.Enum):
            return obj.value
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=_default)}\n\n"



def _serialize_points(nodes):
    """将 TestPointOut 树序列化为 JSON 兼容格式"""
    result = []
    for node in nodes:
        if hasattr(node, 'dict'):
            d = node.dict()
        elif hasattr(node, 'model_dump'):
            d = node.model_dump()
        else:
            d = dict(node)
        # 递归处理 children
        if 'children' in d and d['children']:
            d['children'] = _serialize_points(d['children'])
        result.append(d)
    return result


@router.post("/ai/generate-from-doc")
async def ai_generate_from_doc(
    files: List[UploadFile] = File(...),
    project_name: str = Form(...),
    project_description: str = Form(""),
    test_types: str = Form("functional"),
    use_local_engine: bool = Form(False),
    db: Session = Depends(get_db),
):
    """
    上传多个 Word/PDF 文档，自动解析内容 → AI 生成测试点和用例 → 汇总到知识库
    """
    if not files or all(not f.filename for f in files):
        raise HTTPException(status_code=400, detail="未选择文件")

    # Step 1: 解析所有文档，合并内容
    all_content_parts = []
    file_names = []
    parse_errors = []
    for file in files:
        if not file.filename:
            continue
        try:
            file_bytes = await file.read()
            doc_content = parse_document(file_bytes, file.filename)
            if doc_content.strip():
                all_content_parts.append(f"# 文档: {file.filename}\n\n{doc_content}")
                file_names.append(file.filename)
            else:
                parse_errors.append(f"{file.filename}: 内容为空")
        except Exception as e:
            parse_errors.append(f"{file.filename}: 解析失败 - {str(e)}")

    if not all_content_parts:
        raise HTTPException(status_code=400, detail="所有文件内容均为空或无法解析: " + "; ".join(parse_errors))

    prd_context = "\n\n---\n\n".join(all_content_parts)

    # Step 2: 解析 test_types
    types_list = [t.strip() for t in test_types.split(",") if t.strip()]
    if not types_list:
        types_list = ["functional"]

    # Step 3: 查找或创建项目
    project = db.query(Project).filter(Project.name == project_name).first()
    if not project:
        project = Project(name=project_name, description=project_description, status="active")
        db.add(project)
        db.commit()
        db.refresh(project)

    # Step 4: AI 生成测试点和用例（根据 use_local_engine 决定是否允许回退到本地规则引擎）
    points_tree, generated_cases = build_local_generation(
        project_name=project_name,
        project_description=project_description,
        prd_context=prd_context,
        test_types=types_list,
        use_local_engine=use_local_engine,
    )

    # Step 5: 保存测试点
    created_points = []
    _save_point_tree(db, project.id, points_tree, None, created_points)

    # Step 6: 保存用例
    created_cases = []
    point_name_to_id = {p["name"]: p["id"] for p in created_points}
    for c in generated_cases:
        point_name = c.get("_point_name", "")
        point_id = point_name_to_id.get(point_name)
        case = TestCase(
            project_id=project.id, test_point_id=point_id,
            title=c["title"],
            description=c.get("description", ""),
            preconditions=c.get("preconditions", ""),
            test_steps=c.get("test_steps", "[]"),
            test_data=c.get("test_data", ""),
            test_type=TestType(c.get("test_type", "functional")),
            priority=Priority(c.get("priority", "P2")),
            severity=Severity(c.get("severity", "medium")),
            tags=c.get("tags", ""), author="AI",
            expected_result=c.get("expected_result", ""),
        )
        db.add(case)
        db.flush()
        created_cases.append(case)
    db.commit()
    for c in created_cases:
        db.refresh(c)

    # Step 7: 提取模块并汇总到知识库
    modules = extract_modules_from_content(prd_context)
    tables = extract_tables_from_content(prd_context)
    summary = build_kb_summary(project_name, len(created_points), len(created_cases), modules, prd_context)

    kb_entry = KnowledgeBase(
        project_id=project.id,
        title=f"{project_name} - 用例生成记录",
        knowledge_type=KnowledgeType.BUSINESS,
        source_type="ai_summary",
        source_filename=", ".join(file_names),
        raw_content=prd_context,
        summary=summary,
        extracted_modules=json.dumps(modules, ensure_ascii=False),
        extracted_tables=json.dumps(tables[:5], ensure_ascii=False),
        key_points=json.dumps([], ensure_ascii=False),
        case_count=len(created_cases),
        point_count=len(created_points),
        quality_score=70,
        structure_level="tagged" if modules else "text",
        completeness=min(len(prd_context) // 500, 100),
        version="v1.0",
        tags="AI生成," + project_name,
    )
    db.add(kb_entry)
    db.commit()
    db.refresh(kb_entry)

    # Step 8: 构建返回
    result_points = _build_point_tree(
        db.query(TestPoint).filter(TestPoint.project_id == project.id)
        .order_by(TestPoint.sort_order, TestPoint.id).all(), db
    )
    result_cases = []
    for c in created_cases:
        test_point_name = c.test_point.name if c.test_point else ""
        result_cases.append(TestCaseOut(
            id=c.id, project_id=c.project_id, test_point_id=c.test_point_id,
            title=c.title,
            description=c.description or "", preconditions=c.preconditions or "",
            test_steps=c.test_steps or "[]", test_data=c.test_data or "",
            test_type=c.test_type.value if c.test_type else "functional",
            priority=c.priority.value if c.priority else "P2",
            severity=c.severity.value if c.severity else "medium",
            status="draft", tags=c.tags or "", author="AI",
            expected_result=c.expected_result or "", actual_result="",
            notes="", created_at=c.created_at, updated_at=c.updated_at,
            project_name=project_name, test_point_name=test_point_name,
        ))

    # 反查未覆盖模块
    uncovered = _find_uncovered_modules(prd_context, points_tree, generated_cases)

    return AIGenerateResponse(
        project_id=project.id, points=result_points, cases=result_cases,
        uncovered_modules=uncovered,
    )


def _count_tree_nodes(tree: list) -> int:
    """递归统计树节点总数"""
    count = 0
    for node in (tree or []):
        count += 1
        children = node.get("children", [])
        if children:
            count += _count_tree_nodes(children)
    return count


def _safe_json_str(value, max_len: int = 5000) -> str:
    """将值安全转换为 JSON 字符串，截断超长内容"""
    if value is None:
        return "[]"
    if isinstance(value, (list, dict)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    if len(text) > max_len:
        text = text[:max_len - 3] + "..."
    return text


def _trunc_str(value, max_len: int = 200) -> str:
    """截断字符串到数据库字段长度"""
    text = str(value or "")
    if len(text) > max_len:
        return text[:max_len - 3] + "..."
    return text


def _save_point_tree(db, project_id, tree_nodes, parent_id, created_list):
    """递归保存测试点树，带异常隔离"""
    for idx, node in enumerate(tree_nodes):
        try:
            name = _trunc_str(node.get("name", f"未命名测试点_{idx}"), max_len=200)
            description = _trunc_str(node.get("description", ""), max_len=5000)
            priority_val = node.get("priority", "P2")
            try:
                priority = Priority(priority_val)
            except Exception:
                priority = Priority.P2

            point = TestPoint(
                project_id=project_id,
                parent_id=parent_id,
                name=name,
                description=description,
                priority=priority,
                sort_order=node.get("sort_order", idx),
            )
            db.add(point)
            db.flush()
            created_list.append({"id": point.id, "name": name})

            children = node.get("children", [])
            if children:
                _save_point_tree(db, project_id, children, point.id, created_list)
        except Exception as e:
            log_error(f"  Save test point FAILED: node='{node.get('name', 'unknown')}', error={e}")
            raise


@router.get("/ai/status")
def ai_status():
    provider = detect_llm_availability()
    cfg = get_config()
    return {
        "mode": provider,
        "available_modes": ["local", "codebuddy", "deepseek"],
        "current_provider": cfg.get("provider", "codebuddy"),
        "description": "AI 模式选择：local=本地规则引擎（无需API Key），codebuddy/deepseek=LLM AI生成（需配置API Key）。LLM模式下默认不会自动回退到本地引擎，需要手动选择本地引擎模式。"
    }


# ============================================================
# 文档解析工具（Word / PDF）
# ============================================================
def parse_document(file_bytes: bytes, filename: str) -> str:
    """解析 Word/PDF 文件，提取文字、表格内容"""
    ext = os.path.splitext(filename)[1].lower()
    content_parts = []

    if ext in (".docx", ".doc"):
        try:
            from docx import Document as DocxDocument
            doc = DocxDocument(io.BytesIO(file_bytes))
            for para in doc.paragraphs:
                if para.text.strip():
                    content_parts.append(para.text.strip())
            # 提取表格
            for i, table in enumerate(doc.tables):
                content_parts.append(f"\n[表格 {i + 1}]")
                rows = []
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    rows.append(" | ".join(cells))
                content_parts.extend(rows)
        except Exception as e:
            content_parts.append(f"[Word 解析失败: {str(e)}]")

    elif ext == ".pdf":
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            for page in reader.pages:
                text = page.extract_text()
                if text and text.strip():
                    content_parts.append(text.strip())
        except Exception as e:
            content_parts.append(f"[PDF 解析失败: {str(e)}]")

    elif ext == ".txt":
        try:
            content_parts.append(file_bytes.decode("utf-8"))
        except Exception:
            content_parts.append(file_bytes.decode("gbk", errors="ignore"))

    else:
        # 尝试作为文本解析
        try:
            content_parts.append(file_bytes.decode("utf-8"))
        except Exception:
            content_parts.append(f"[不支持的文件格式: {ext}]")

    return "\n\n".join(content_parts)


def extract_modules_from_content(content: str) -> list:
    """从文档内容中提取功能模块"""
    modules = set()
    patterns = [
        r'([\u4e00-\u9fa5a-zA-Z0-9]{2,15})(?:列表|管理|页面|功能|模块|配置|设置|中心)',
        r'(?:模块|功能|菜单)[：:]\s*([\u4e00-\u9fa5a-zA-Z0-9]{2,20})',
        r'#+\s*([\u4e00-\u9fa5a-zA-Z0-9]{2,20})',
    ]
    for pattern in patterns:
        matches = re.findall(pattern, content)
        for m in matches:
            name = m if isinstance(m, str) else m[0]
            if 2 <= len(name) <= 20 and name not in modules:
                modules.add(name)
    return list(modules)[:10]


def extract_tables_from_content(content: str) -> list:
    """从文本中识别表格行"""
    tables = []
    lines = content.split("\n")
    current_table = []
    for line in lines:
        if " | " in line and line.count("|") >= 2:
            current_table.append(line.strip())
        else:
            if len(current_table) >= 2:
                tables.append(current_table)
            current_table = []
    if len(current_table) >= 2:
        tables.append(current_table)
    return tables


def build_kb_summary(project_name: str, points_count: int, cases_count: int, modules: list, prd_snippet: str) -> str:
    """生成知识库总结"""
    summary = f"""# {project_name} - AI 用例生成总结

## 基本信息
- 项目名称：{project_name}
- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}
- 测试点数：{points_count}
- 用例数：{cases_count}

## 识别到的功能模块
{chr(10).join(f'- {m}' for m in modules) if modules else '- 未识别到明确模块'}

## 需求文档摘要
{prd_snippet[:500]}{'...' if len(prd_snippet) > 500 else ''}

## 版本信息
- 本次为自动生成，后续可通过 AI 对话调整用例
- 建议人工复核后用于测试执行
"""
    return summary


# ============================================================
# 知识库 API —— 四维度分类 + RAG 检索增强
# ============================================================

# 四维度中文映射
KNOWLEDGE_TYPE_CN = {
    "business": "业务知识",
    "technical": "技术规范",
    "test_asset": "测试资产",
    "quality_feedback": "质量反馈",
}


def _kb_to_out(e, project_name="") -> KnowledgeBaseOut:
    """将 KnowledgeBase ORM 对象转为 KnowledgeBaseOut"""
    return KnowledgeBaseOut(
        id=e.id, project_id=e.project_id, title=e.title,
        knowledge_type=e.knowledge_type.value if e.knowledge_type else "business",
        business_scope=e.business_scope or "",
        source_type=e.source_type or "upload",
        source_filename=e.source_filename or "",
        source_url=e.source_url or "",
        raw_content=e.raw_content or "", summary=e.summary or "",
        extracted_modules=e.extracted_modules or "[]",
        extracted_tables=e.extracted_tables or "[]",
        key_points=e.key_points or "[]",
        chunk_count=e.chunk_count or 0,
        vector_ready=e.vector_ready or 0,
        quality_score=e.quality_score or 0,
        structure_level=e.structure_level or "text",
        completeness=e.completeness or 0,
        is_deprecated=e.is_deprecated or 0,
        case_count=e.case_count or 0, point_count=e.point_count or 0,
        version=e.version or "", tags=e.tags or "",
        created_at=e.created_at, updated_at=e.updated_at,
        project_name=project_name,
    )


@router.get("/knowledge-base", response_model=List[KnowledgeBaseOut])
def list_knowledge_base(
    project_id: Optional[int] = Query(None),
    knowledge_type: Optional[str] = Query(None, description="四维度筛选: business/technical/test_asset/quality_feedback"),
    business_scope: Optional[str] = Query(None, description="业务范围/子系统筛选"),
    is_deprecated: Optional[int] = Query(None, description="过时筛选: 0=有效, 1=已过时"),
    vector_ready: Optional[int] = Query(None, description="向量化筛选: 0=未处理, 1=已处理"),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """知识库列表 —— 支持四维度分类筛选、质量状态筛选"""
    q = db.query(KnowledgeBase)
    if project_id:
        q = q.filter(KnowledgeBase.project_id == project_id)
    if knowledge_type:
        q = q.filter(KnowledgeBase.knowledge_type == knowledge_type)
    if business_scope:
        q = q.filter(KnowledgeBase.business_scope.contains(business_scope))
    if is_deprecated is not None:
        q = q.filter(KnowledgeBase.is_deprecated == is_deprecated)
    if vector_ready is not None:
        q = q.filter(KnowledgeBase.vector_ready == vector_ready)
    if search:
        q = q.filter(
            KnowledgeBase.title.contains(search) |
            KnowledgeBase.summary.contains(search) |
            KnowledgeBase.tags.contains(search)
        )
    entries = q.order_by(KnowledgeBase.quality_score.desc(), KnowledgeBase.id.desc()).all()
    result = []
    for e in entries:
        project_name = e.project.name if e.project else ""
        result.append(_kb_to_out(e, project_name))
    return result


@router.get("/knowledge-base/stats", response_model=KnowledgeBaseStats)
def knowledge_base_stats(db: Session = Depends(get_db)):
    """知识库仪表盘统计 —— 四维度分布、向量化率、质量评分等"""
    entries = db.query(KnowledgeBase).all()
    total = len(entries)
    by_type = {}
    total_chunks = 0
    total_quality = 0
    vectorized = 0
    deprecated = 0
    by_scope = {}

    for e in entries:
        kt = e.knowledge_type.value if e.knowledge_type else "business"
        by_type[kt] = by_type.get(kt, 0) + 1
        total_chunks += (e.chunk_count or 0)
        total_quality += (e.quality_score or 0)
        if e.vector_ready:
            vectorized += 1
        if e.is_deprecated:
            deprecated += 1
        if e.business_scope:
            by_scope[e.business_scope] = by_scope.get(e.business_scope, 0) + 1

    avg_quality = round(total_quality / total, 1) if total > 0 else 0.0

    return KnowledgeBaseStats(
        total_entries=total,
        by_type=by_type,
        vectorized_count=vectorized,
        avg_quality_score=avg_quality,
        deprecated_count=deprecated,
        total_chunks=total_chunks,
        by_business_scope=by_scope,
    )


@router.get("/knowledge-base/{kb_id}", response_model=KnowledgeBaseOut)
def get_knowledge_base(kb_id: int, db: Session = Depends(get_db)):
    """知识库详情"""
    e = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="知识库条目不存在")
    project_name = e.project.name if e.project else ""
    return _kb_to_out(e, project_name)


@router.post("/knowledge-base", response_model=KnowledgeBaseOut)
def create_knowledge_base(data: KnowledgeBaseCreate, db: Session = Depends(get_db)):
    """手动创建知识库条目 —— 支持四维度分类"""
    entry = KnowledgeBase(
        project_id=data.project_id,
        title=data.title,
        knowledge_type=KnowledgeType(data.knowledge_type),
        business_scope=data.business_scope,
        source_type=data.source_type,
        source_filename=data.source_filename,
        source_url=data.source_url,
        raw_content=data.raw_content,
        summary=data.summary,
        extracted_modules=data.extracted_modules,
        extracted_tables=data.extracted_tables,
        key_points=data.key_points,
        chunk_count=data.chunk_count,
        vector_ready=data.vector_ready,
        quality_score=data.quality_score,
        structure_level=data.structure_level,
        completeness=data.completeness,
        is_deprecated=data.is_deprecated,
        case_count=data.case_count,
        point_count=data.point_count,
        version=data.version,
        tags=data.tags,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    project_name = entry.project.name if entry.project else ""
    return _kb_to_out(entry, project_name)


@router.put("/knowledge-base/{kb_id}", response_model=KnowledgeBaseOut)
def update_knowledge_base(kb_id: int, data: KnowledgeBaseUpdate, db: Session = Depends(get_db)):
    """更新知识库条目"""
    entry = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="知识库条目不存在")
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        if k == "knowledge_type" and v:
            v = KnowledgeType(v)
        setattr(entry, k, v)
    entry.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(entry)
    project_name = entry.project.name if entry.project else ""
    return _kb_to_out(entry, project_name)


@router.post("/knowledge-base/upload")
async def upload_documents(
    files: List[UploadFile] = File(...),
    project_id: Optional[int] = Form(None),
    knowledge_type: str = Form("business"),
    business_scope: str = Form(""),
    db: Session = Depends(get_db),
):
    """上传多个 Word/PDF 文档，自动解析并存入知识库（支持四维度分类）"""
    if not files or all(not f.filename for f in files):
        raise HTTPException(status_code=400, detail="未选择文件")

    results = []
    errors = []

    for file in files:
        if not file.filename:
            continue

        try:
            file_bytes = await file.read()
            content = parse_document(file_bytes, file.filename)

            if not content.strip():
                errors.append(f"{file.filename}: 文件内容为空或无法解析")
                continue

            modules = extract_modules_from_content(content)
            tables = extract_tables_from_content(content)
            key_points = extract_key_points_from_content(content)

            # 根据内容质量自动评分
            quality_score, structure_level = evaluate_content_quality(content, modules, tables)

            entry = KnowledgeBase(
                project_id=project_id,
                title=os.path.splitext(file.filename)[0],
                knowledge_type=KnowledgeType(knowledge_type),
                business_scope=business_scope,
                source_type="upload",
                source_filename=file.filename,
                raw_content=content,
                summary="",
                extracted_modules=json.dumps(modules, ensure_ascii=False),
                extracted_tables=json.dumps(tables[:5], ensure_ascii=False),
                key_points=json.dumps(key_points, ensure_ascii=False),
                quality_score=quality_score,
                structure_level=structure_level,
                completeness=min(len(content) // 500, 100),  # 粗略估算完整度
                case_count=0,
                point_count=0,
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)

            results.append({
                "id": entry.id,
                "title": entry.title,
                "filename": file.filename,
                "knowledge_type": knowledge_type,
                "business_scope": business_scope,
                "content": content,
                "modules": modules,
                "key_points": key_points,
                "tables_count": len(tables),
                "content_length": len(content),
                "quality_score": quality_score,
                "structure_level": structure_level,
            })
        except Exception as e:
            errors.append(f"{file.filename}: 上传失败 - {str(e)}")

    return {
        "success": True,
        "uploaded": len(results),
        "results": results,
        "errors": errors,
    }


@router.delete("/knowledge-base/{kb_id}")
def delete_knowledge_base(kb_id: int, db: Session = Depends(get_db)):
    """删除知识库条目"""
    entry = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="知识库条目不存在")
    db.delete(entry)
    db.commit()
    return {"ok": True}


@router.post("/knowledge-base/batch-vectorize")
def batch_vectorize(ids: List[int], db: Session = Depends(get_db)):
    """批量标记知识库条目为已向量化"""
    updated = db.query(KnowledgeBase).filter(KnowledgeBase.id.in_(ids)).update(
        {"vector_ready": 1}, synchronize_session=False
    )
    db.commit()
    return {"ok": True, "updated": updated}


# ============================================================
# 知识库内容分析辅助函数
# ============================================================
def extract_key_points_from_content(content: str) -> list:
    """从文档内容中提取关键业务规则/约束条件"""
    key_points = []
    # 识别带编号的规则/约束/要求
    patterns = [
        r'(?:规则|约束|条件|要求|必须|禁止|不允许|应当)[：:]\s*(.+?)(?:[。；;]|\n|$)',
        r'(?:\d+[.、)）]\s*)(.+?(?:规则|约束|条件|要求|必须|禁止|不允许).+?)(?:[。；;]|\n|$)',
    ]
    for pattern in patterns:
        matches = re.findall(pattern, content)
        for m in matches:
            text = m.strip()
            if 5 <= len(text) <= 200 and text not in key_points:
                key_points.append(text)
    return key_points[:20]


def evaluate_content_quality(content: str, modules: list, tables: list) -> tuple:
    """评估内容质量，返回 (quality_score, structure_level)"""
    score = 30  # 基础分
    structure = "text"

    # 有模块识别 +15
    if modules:
        score += 15
        structure = "tagged"
    # 有表格结构 +20
    if tables:
        score += 20
        structure = "table" if structure == "text" else "api_spec"
    # 内容长度合理 (2000-50000字符) +15
    length = len(content)
    if 2000 <= length <= 50000:
        score += 15
    elif length > 50000:
        score += 10
    # 有关键词密度 +10
    tech_keywords = ["接口", "API", "请求", "响应", "字段", "参数", "数据库", "表结构", "流程", "状态"]
    keyword_count = sum(1 for kw in tech_keywords if kw in content)
    score += min(keyword_count * 2, 10)
    # 有明确的章节标题 +10
    if len(re.findall(r'#+\s|第[一二三四五六七八九十\d]+章|第[一二三四五六七八九十\d]+节', content)) >= 3:
        score += 10
        if structure == "text":
            structure = "tagged"

    return min(score, 100), structure


# ============================================================
# AI 对话接口（CodeBuddy / DeepSeek，LLM 驱动操作执行）
# ============================================================
@router.post("/ai/chat", response_model=AIChatResponse)
def ai_chat(data: AIChatRequest, db: Session = Depends(get_db)):
    """
    AI 对话接口：通过 LLM 理解用户意图，返回文本回复 + 执行数据库操作。
    支持 codebuddy（IDE AI）/ deepseek（DeepSeek API）。
    LLM 返回 JSON：{"reply": "...", "actions": [...]}
    后端解析 actions 并执行真实 CRUD。
    """
    project = db.query(Project).filter(Project.id == data.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    message = data.message.strip()
    provider = data.provider or get_current_provider()
    if provider == "local":
        provider = "codebuddy"  # 不再支持 local 模式

    # 构建上下文信息
    cases_count = db.query(TestCase).filter(TestCase.project_id == data.project_id).count()
    points_count = db.query(TestPoint).filter(TestPoint.project_id == data.project_id).count()

    context = f"""当前项目状态：
- 测试点数量：{points_count} 个
- 用例数量：{cases_count} 条"""

    if data.context:
        context = data.context + "\n\n" + context

    # 构建用例列表上下文（供 LLM 参考，最多 50 条避免 token 过大）
    cases_context = _build_cases_context(data.project_id, data.target_ids, db)

    # 调用 LLM 对话，返回 {"reply": "...", "actions": [...]}
    result = chat_with_llm(
        project_name=project.name,
        project_description=project.description or "",
        context=context,
        message=message,
        provider=provider,
        cases_context=cases_context,
    )

    reply_text = result.get("reply", "")
    llm_actions = result.get("actions", [])

    # 执行 LLM 返回的操作
    executed_actions = _execute_actions(llm_actions, data.project_id, db)

    return AIChatResponse(
        reply=reply_text,
        actions=executed_actions,
        provider=provider,
    )


def _build_cases_context(project_id: int, target_ids: List[int], db: Session) -> str:
    """构建用例上下文供 LLM 参考"""
    query = db.query(TestCase).filter(TestCase.project_id == project_id)
    if target_ids:
        query = query.filter(TestCase.id.in_(target_ids))
    cases = query.order_by(TestCase.id).limit(50).all()

    if not cases:
        return ""

    lines = ["当前项目用例列表（供参考，最多显示50条）："]
    for c in cases:
        tp_name = c.test_point.name if c.test_point else "无"
        lines.append(
            f"  [ID:{c.id}] {c.title} | "
            f"优先级:{c.priority.value if c.priority else 'P2'} | "
            f"类型:{c.test_type.value if c.test_type else 'functional'} | "
            f"严重程度:{c.severity.value if c.severity else 'medium'} | "
            f"状态:{c.status.value if c.status else 'draft'} | "
            f"测试点:{tp_name}"
        )
    return "\n".join(lines)


def _execute_actions(actions: List[dict], project_id: int, db: Session) -> List[dict]:
    """执行 LLM 返回的 actions，操作真实数据库"""
    executed = []

    for action in actions:
        action_type = action.get("type", "")
        try:
            result = _exec_single_action(action, project_id, db)
            if result:
                executed.append(result)
        except Exception as e:
            executed.append({
                "type": "error",
                "original": action,
                "error": str(e),
            })

    if executed:
        db.commit()
    return executed


def _exec_single_action(action: dict, project_id: int, db: Session) -> Optional[dict]:
    """执行单个操作"""
    atype = action.get("type", "")

    # --- 修改优先级 ---
    if atype == "update_case_priority":
        case_ids = action.get("case_ids", [])
        priority_str = action.get("priority", "P2")
        priority_val = Priority(priority_str)
        cases = _resolve_cases(case_ids, project_id, db)
        count = 0
        for c in cases:
            c.priority = priority_val
            count += 1
        return {"type": atype, "count": count, "priority": priority_str, "ids": [c.id for c in cases]}

    # --- 修改严重程度 ---
    if atype == "update_case_severity":
        case_ids = action.get("case_ids", [])
        severity_str = action.get("severity", "medium")
        severity_val = Severity(severity_str)
        cases = _resolve_cases(case_ids, project_id, db)
        count = 0
        for c in cases:
            c.severity = severity_val
            count += 1
        return {"type": atype, "count": count, "severity": severity_str, "ids": [c.id for c in cases]}

    # --- 修改状态 ---
    if atype == "update_case_status":
        case_ids = action.get("case_ids", [])
        status_str = action.get("status", "draft")
        status_val = TestCaseStatus(status_str)
        cases = _resolve_cases(case_ids, project_id, db)
        count = 0
        for c in cases:
            c.status = status_val
            count += 1
        return {"type": atype, "count": count, "status": status_str, "ids": [c.id for c in cases]}

    # --- 修改标题 ---
    if atype == "update_case_title":
        case_id = action.get("case_id")
        new_title = action.get("title", "")
        case = db.query(TestCase).filter(TestCase.id == case_id, TestCase.project_id == project_id).first()
        if case and new_title:
            old_title = case.title
            case.title = new_title
            return {"type": atype, "case_id": case_id, "old_title": old_title, "new_title": new_title}
        return None

    # --- 修改其他字段 ---
    if atype == "update_case_field":
        case_ids = action.get("case_ids", [])
        field = action.get("field", "")
        value = action.get("value", "")
        allowed_fields = {"description", "preconditions", "test_steps", "test_data", "expected_result", "notes", "author", "tags"}
        if field not in allowed_fields:
            return {"type": "error", "error": f"不支持的字段: {field}"}
        cases = _resolve_cases(case_ids, project_id, db)
        count = 0
        for c in cases:
            setattr(c, field, value)
            count += 1
        return {"type": atype, "count": count, "field": field, "ids": [c.id for c in cases]}

    # --- 删除用例（支持 case_ids 和 match_title 模糊匹配） ---
    if atype == "delete_cases":
        case_ids = action.get("case_ids", []) or []
        match_title = action.get("match_title", "").strip()
        if not case_ids and not match_title:
            return {"type": "error", "error": "删除操作必须指定 case_ids 或 match_title"}
        # 通过 ID 查询
        query = db.query(TestCase).filter(TestCase.project_id == project_id)
        if case_ids:
            query = query.filter(TestCase.id.in_(case_ids))
        # 通过标题模糊匹配
        if match_title:
            query = query.filter(TestCase.title.like(f"%{match_title}%"))
        targets = query.all()
        deleted_info = []
        for c in targets:
            deleted_info.append({"id": c.id, "title": c.title})
            db.delete(c)
        return {"type": atype, "deleted": deleted_info, "count": len(deleted_info)}

    # --- 新建用例 ---
    if atype == "create_case":
        title = action.get("title", "未命名用例")
        priority_str = action.get("priority", "P2")
        test_type_str = action.get("test_type", "functional")
        severity_str = action.get("severity", "medium")
        description = action.get("description", "")
        test_point_id = action.get("test_point_id") or None
        case = TestCase(
            project_id=project_id,
            title=title,
            description=description,
            test_type=TestType(test_type_str) if test_type_str in [e.value for e in TestType] else TestType.FUNCTIONAL,
            priority=Priority(priority_str) if priority_str in [e.value for e in Priority] else Priority.P2,
            severity=Severity(severity_str) if severity_str in [e.value for e in Severity] else Severity.MEDIUM,
            status=TestCaseStatus.DRAFT,
            test_point_id=test_point_id,
        )
        db.add(case)
        db.flush()
        return {"type": atype, "id": case.id, "title": title}

    # --- 新建测试点 ---
    if atype == "create_test_point":
        name = action.get("name", "未命名测试点")
        parent_id = action.get("parent_id") or None
        priority_str = action.get("priority", "P2")
        point = TestPoint(
            project_id=project_id,
            name=name,
            parent_id=parent_id,
            priority=Priority(priority_str) if priority_str in [e.value for e in Priority] else Priority.P2,
        )
        db.add(point)
        db.flush()
        return {"type": atype, "id": point.id, "name": name}

    # --- 删除测试点 ---
    if atype == "delete_test_points":
        point_ids = action.get("point_ids", [])
        if not point_ids:
            return {"type": "error", "error": "删除操作必须指定 point_ids"}
        deleted_info = []
        for pid in point_ids:
            p = db.query(TestPoint).filter(TestPoint.id == pid, TestPoint.project_id == project_id).first()
            if p:
                deleted_info.append({"id": p.id, "name": p.name})
                db.delete(p)
        return {"type": atype, "deleted": deleted_info, "count": len(deleted_info)}

    # --- 调整排序 ---
    if atype == "reorder_cases":
        case_ids = action.get("case_ids", [])
        for idx, cid in enumerate(case_ids):
            c = db.query(TestCase).filter(TestCase.id == cid, TestCase.project_id == project_id).first()
            if c:
                c.sort_order = idx
        return {"type": atype, "count": len(case_ids), "ids": case_ids}

    # --- 批量修改 ---
    if atype == "batch_update_cases":
        case_ids = action.get("case_ids", [])
        changes = action.get("changes", {})
        cases = _resolve_cases(case_ids, project_id, db)
        count = 0
        for c in cases:
            if "priority" in changes:
                c.priority = Priority(changes["priority"])
            if "severity" in changes:
                c.severity = Severity(changes["severity"])
            if "status" in changes:
                c.status = TestCaseStatus(changes["status"])
            if "description" in changes:
                c.description = changes["description"]
            if "title" in changes:
                c.title = changes["title"]
            count += 1
        return {"type": atype, "count": count, "changes": changes, "ids": [c.id for c in cases]}

    # --- 未知操作 ---
    return {"type": "unknown", "original": action}


def _resolve_cases(case_ids: List[int], project_id: int, db: Session) -> list:
    """根据 case_ids 解析目标用例列表，空列表 = 全部"""
    if case_ids:
        return db.query(TestCase).filter(
            TestCase.id.in_(case_ids),
            TestCase.project_id == project_id,
        ).all()
    else:
        return db.query(TestCase).filter(TestCase.project_id == project_id).all()


# ============================================================
# LLM 配置 API
# ============================================================
@router.get("/ai/config")
def get_ai_config():
    """获取当前 AI 配置"""
    cfg = get_config()
    # 隐藏 API Key（codebuddy 和 deepseek 都需要处理）
    safe_cfg = json.loads(json.dumps(cfg))
    for provider_key in ("codebuddy", "deepseek"):
        if provider_key in safe_cfg and "api_key" in safe_cfg[provider_key]:
            key = safe_cfg[provider_key]["api_key"]
            if key:
                safe_cfg[provider_key]["api_key"] = key[:4] + "****" + key[-4:] if len(key) > 8 else "****"
    return safe_cfg


@router.post("/ai/config")
def update_ai_config(data: dict, db: Session = Depends(get_db)):
    """更新 AI 配置，支持 codebuddy 和 deepseek 两个 provider"""
    cfg = get_config()
    if "provider" in data:
        cfg["provider"] = data["provider"]

    # 统一处理 codebuddy 和 deepseek 的配置更新
    for provider_key in ("codebuddy", "deepseek"):
        if provider_key in data:
            ps = data[provider_key]
            if provider_key not in cfg:
                cfg[provider_key] = {}
            if "api_key" in ps:
                cfg[provider_key]["api_key"] = ps["api_key"]
            if "model" in ps:
                cfg[provider_key]["model"] = ps["model"]
            if "api_base" in ps:
                cfg[provider_key]["api_base"] = ps["api_base"]

    save_config(cfg)
    return {"ok": True, "provider": cfg["provider"]}


# ============================================================
# AI 模型列表 API
# ============================================================
@router.get("/ai/models")
def get_ai_models(provider: str = ""):
    """获取可用模型列表，支持按 provider 过滤"""
    from llm_service import get_available_models
    return get_available_models(provider or None)


@router.post("/ai/models/custom")
def add_ai_custom_model(data: dict):
    """添加自定义模型"""
    from llm_service import add_custom_model
    return add_custom_model(
        provider=data.get("provider", ""),
        value=data.get("value", ""),
        label=data.get("label", ""),
        provider_label=data.get("provider_label", ""),
    )


# ============================================================
# 导出 API
# ============================================================
@router.post("/export/excel")
def export_excel(data: ExportRequest, db: Session = Depends(get_db)):
    q = db.query(TestCase)
    if data.case_ids:
        q = q.filter(TestCase.id.in_(data.case_ids))
    cases = q.order_by(TestCase.project_id, TestCase.priority, TestCase.id).all()

    wb = Workbook()
    ws = wb.active
    ws.title = "测试用例"

    headers = ["ID", "项目", "测试点", "标题", "描述", "前置条件", "测试步骤", "测试数据",
               "测试类型", "优先级", "严重程度", "状态", "标签", "作者",
               "预期结果", "实际结果", "备注", "创建时间", "更新时间"]
    ws.append(headers)

    for c in cases:
        project_name = c.project.name if c.project else ""
        test_point_name = c.test_point.name if c.test_point else ""
        test_type_cn = TEST_TYPE_CN.get(c.test_type.value, c.test_type.value) if c.test_type else ""
        ws.append([
            c.id, project_name, test_point_name, c.title, c.description, c.preconditions,
            c.test_steps, c.test_data,
            test_type_cn,
            c.priority.value if c.priority else "",
            c.severity.value if c.severity else "",
            c.status.value if c.status else "",
            c.tags, c.author,
            c.expected_result, c.actual_result, c.notes,
            c.created_at.strftime("%Y-%m-%d %H:%M") if c.created_at else "",
            c.updated_at.strftime("%Y-%m-%d %H:%M") if c.updated_at else "",
        ])

    col_widths = [6, 12, 15, 30, 30, 20, 40, 15, 12, 8, 8, 8, 15, 10, 30, 20, 20, 16, 16]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    from fastapi.responses import StreamingResponse
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=test_cases.xlsx"}
    )


@router.post("/export/markdown")
def export_markdown(data: ExportRequest, db: Session = Depends(get_db)):
    q = db.query(TestCase)
    if data.case_ids:
        q = q.filter(TestCase.id.in_(data.case_ids))
    cases = q.order_by(TestCase.project_id, TestCase.priority, TestCase.id).all()

    lines = ["# 测试用例导出", f"\n导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}", f"共 {len(cases)} 条用例\n"]

    current_project = None
    for c in cases:
        project_name = c.project.name if c.project else "未分类"
        if project_name != current_project:
            current_project = project_name
            lines.append(f"\n## {project_name}\n")

        lines.append(f"### [{c.priority.value if c.priority else 'P2'}] {c.title}")
        lines.append(f"- **ID**: {c.id}")
        if c.test_point:
            lines.append(f"- **测试点**: {c.test_point.name}")
        lines.append(f"- **类型**: {c.test_type.value if c.test_type else '-'}")
        lines.append(f"- **严重程度**: {c.severity.value if c.severity else '-'}")
        lines.append(f"- **状态**: {c.status.value if c.status else '-'}")
        if c.description:
            lines.append(f"- **描述**: {c.description}")
        if c.preconditions:
            lines.append(f"- **前置条件**: {c.preconditions}")
        if c.test_steps and c.test_steps != "[]":
            try:
                steps = json.loads(c.test_steps)
                lines.append("- **测试步骤**:")
                for s in steps:
                    lines.append(f"  {s['step']}. {s['action']} → 预期：{s['expected']}")
            except json.JSONDecodeError:
                lines.append(f"- **测试步骤**: {c.test_steps}")
        if c.expected_result:
            lines.append(f"- **预期结果**: {c.expected_result}")
        lines.append("")

    from fastapi.responses import PlainTextResponse
    return PlainTextResponse("\n".join(lines), media_type="text/markdown",
                             headers={"Content-Disposition": "attachment; filename=test_cases.md"})


# ============================================================
# 统计 API
# ============================================================
@router.get("/stats", response_model=StatsOut)
def get_stats(db: Session = Depends(get_db)):
    total_cases = db.query(TestCase).count()
    total_projects = db.query(Project).count()
    total_test_points = db.query(TestPoint).count()

    by_type = {}
    for t in TestType:
        by_type[t.value] = db.query(TestCase).filter(TestCase.test_type == t).count()

    by_priority = {}
    for p in Priority:
        by_priority[p.value] = db.query(TestCase).filter(TestCase.priority == p).count()

    by_status = {}
    for s in TestCaseStatus:
        by_status[s.value] = db.query(TestCase).filter(TestCase.status == s).count()

    return StatsOut(
        total_cases=total_cases, total_projects=total_projects,
        total_test_points=total_test_points,
        by_type=by_type, by_priority=by_priority, by_status=by_status,
    )


# ============================================================
# Test Run API（简化版）
# ============================================================
@router.get("/runs", response_model=List[TestRunOut])
def list_runs(db: Session = Depends(get_db)):
    runs = db.query(TestRun).order_by(TestRun.id.desc()).all()
    return runs


@router.post("/runs", response_model=TestRunOut)
def create_run(name: str = "", db: Session = Depends(get_db)):
    run = TestRun(name=name or f"Test Run {datetime.now().strftime('%Y%m%d-%H%M')}")
    db.add(run)
    db.commit()
    db.refresh(run)
    return run
