"""API 路由 —— 项目 + 树形测试点 + 用例 CRUD + AI 生成 + 知识库 + 导出"""

import json
import io
import os
import re
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from sqlalchemy.orm import Session
from openpyxl import Workbook

from database import get_db, init_db
from models import Project, TestPoint, TestCase, TestRun, KnowledgeBase, TestType, Priority, Severity, TestCaseStatus
from schemas import (
    ProjectCreate, ProjectUpdate, ProjectOut,
    TestPointCreate, TestPointUpdate, TestPointOut,
    TestCaseCreate, TestCaseUpdate, TestCaseOut,
    AIGenerateRequest, AIGenerateResponse,
    AIChatRequest, AIChatResponse,
    KnowledgeBaseCreate, KnowledgeBaseUpdate, KnowledgeBaseOut,
    TestRunOut, StatsOut, ExportRequest,
)
from ai_service import build_local_generation, detect_llm_availability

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
@router.get("/projects", response_model=List[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.id.desc()).all()
    result = []
    for p in projects:
        case_count = db.query(TestCase).filter(TestCase.project_id == p.id).count()
        point_count = db.query(TestPoint).filter(TestPoint.project_id == p.id).count()
        result.append(ProjectOut(
            id=p.id, name=p.name, description=p.description or "",
            tick=p.tick or "", test_start_date=p.test_start_date or "",
            release_date=p.release_date or "", version=p.version or "",
            owner=p.owner or "", status=p.status or "active",
            created_at=p.created_at, updated_at=p.updated_at,
            test_case_count=case_count, test_point_count=point_count,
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
    case_count = db.query(TestCase).filter(TestCase.project_id == project.id).count()
    point_count = db.query(TestPoint).filter(TestPoint.project_id == project.id).count()
    return ProjectOut(
        id=project.id, name=project.name, description=project.description or "",
        tick=project.tick or "", test_start_date=project.test_start_date or "",
        release_date=project.release_date or "", version=project.version or "",
        owner=project.owner or "", status=project.status or "active",
        created_at=project.created_at, updated_at=project.updated_at,
        test_case_count=case_count, test_point_count=point_count,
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
def _build_point_tree(points, db):
    """将扁平测试点列表构建为树形结构"""
    point_map = {}
    roots = []
    for p in points:
        module_name = p.project.name if p.project else ""
        case_count = db.query(TestCase).filter(TestCase.test_point_id == p.id).count()
        node = TestPointOut(
            id=p.id, project_id=p.project_id, parent_id=p.parent_id,
            name=p.name, description=p.description or "",
            priority=p.priority.value if p.priority else "P2",
            status=p.status or "draft", tags=p.tags or "",
            sort_order=p.sort_order or 0,
            created_at=p.created_at, updated_at=p.updated_at,
            project_name=module_name, test_case_count=case_count,
            children=[],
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
    for p in points:
        module_name = p.project.name if p.project else ""
        case_count = db.query(TestCase).filter(TestCase.test_point_id == p.id).count()
        result.append(TestPointOut(
            id=p.id, project_id=p.project_id, parent_id=p.parent_id,
            name=p.name, description=p.description or "",
            priority=p.priority.value if p.priority else "P2",
            status=p.status or "draft", tags=p.tags or "",
            sort_order=p.sort_order or 0,
            created_at=p.created_at, updated_at=p.updated_at,
            project_name=module_name, test_case_count=case_count,
            children=[],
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
    return TestPointOut(
        id=point.id, project_id=point.project_id, parent_id=point.parent_id,
        name=point.name, description=point.description or "",
        priority=point.priority.value if point.priority else "P2",
        status=point.status or "draft", tags=point.tags or "",
        sort_order=point.sort_order or 0,
        created_at=point.created_at, updated_at=point.updated_at,
        project_name=project_name, test_case_count=0,
        children=[],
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
    return TestPointOut(
        id=point.id, project_id=point.project_id, parent_id=point.parent_id,
        name=point.name, description=point.description or "",
        priority=point.priority.value if point.priority else "P2",
        status=point.status or "draft", tags=point.tags or "",
        sort_order=point.sort_order or 0,
        created_at=point.created_at, updated_at=point.updated_at,
        project_name=project_name, test_case_count=case_count,
        children=[],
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
    for c in cases:
        project_name = c.project.name if c.project else ""
        test_point_name = c.test_point.name if c.test_point else ""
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
        ))
    return result


@router.get("/cases/{case_id}", response_model=TestCaseOut)
def get_case(case_id: int, db: Session = Depends(get_db)):
    c = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="用例不存在")
    project_name = c.project.name if c.project else ""
    test_point_name = c.test_point.name if c.test_point else ""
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

    # Step 1: 用规则引擎生成树形测试点 + 用例
    points_tree, generated_cases = build_local_generation(
        project_name=data.project_name,
        project_description=data.project_description,
        prd_context=data.prd_context,
        test_types=data.test_types,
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

    return AIGenerateResponse(project_id=project.id, points=result_points, cases=result_cases)


@router.post("/ai/generate-from-doc")
async def ai_generate_from_doc(
    files: List[UploadFile] = File(...),
    project_name: str = Form(...),
    project_description: str = Form(""),
    test_types: str = Form("functional"),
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

    # Step 4: AI 生成测试点和用例
    points_tree, generated_cases = build_local_generation(
        project_name=project_name,
        project_description=project_description,
        prd_context=prd_context,
        test_types=types_list,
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
        source_type="ai_summary",
        source_filename=", ".join(file_names),
        raw_content=prd_context,
        summary=summary,
        extracted_modules=json.dumps(modules, ensure_ascii=False),
        extracted_tables=json.dumps(tables[:5], ensure_ascii=False),
        case_count=len(created_cases),
        point_count=len(created_points),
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

    return AIGenerateResponse(project_id=project.id, points=result_points, cases=result_cases)


def _save_point_tree(db, project_id, tree_nodes, parent_id, created_list):
    """递归保存测试点树"""
    for node in tree_nodes:
        point = TestPoint(
            project_id=project_id,
            parent_id=parent_id,
            name=node["name"],
            description=node.get("description", ""),
            priority=Priority(node.get("priority", "P2")),
            sort_order=node.get("sort_order", 0),
        )
        db.add(point)
        db.flush()
        created_list.append({"id": point.id, "name": node["name"]})

        children = node.get("children", [])
        if children:
            _save_point_tree(db, project_id, children, point.id, created_list)


@router.get("/ai/status")
def ai_status():
    return {
        "mode": detect_llm_availability(),
        "available_modes": ["local"],
        "description": "当前使用本地规则引擎生成（基于 test-master 规范模板）。输入 PRD 后自动按树形结构拆分测试点并生成用例。"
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
# 知识库 API
# ============================================================
@router.get("/knowledge-base", response_model=List[KnowledgeBaseOut])
def list_knowledge_base(
    project_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(KnowledgeBase)
    if project_id:
        q = q.filter(KnowledgeBase.project_id == project_id)
    if search:
        q = q.filter(KnowledgeBase.title.contains(search))
    entries = q.order_by(KnowledgeBase.id.desc()).all()
    result = []
    for e in entries:
        project_name = e.project.name if e.project else ""
        result.append(KnowledgeBaseOut(
            id=e.id, project_id=e.project_id, title=e.title,
            source_type=e.source_type or "upload",
            source_filename=e.source_filename or "",
            raw_content=e.raw_content or "", summary=e.summary or "",
            extracted_modules=e.extracted_modules or "[]",
            extracted_tables=e.extracted_tables or "[]",
            case_count=e.case_count or 0, point_count=e.point_count or 0,
            version=e.version or "", tags=e.tags or "",
            created_at=e.created_at, updated_at=e.updated_at,
            project_name=project_name,
        ))
    return result


@router.get("/knowledge-base/{kb_id}", response_model=KnowledgeBaseOut)
def get_knowledge_base(kb_id: int, db: Session = Depends(get_db)):
    e = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="知识库条目不存在")
    project_name = e.project.name if e.project else ""
    return KnowledgeBaseOut(
        id=e.id, project_id=e.project_id, title=e.title,
        source_type=e.source_type or "upload",
        source_filename=e.source_filename or "",
        raw_content=e.raw_content or "", summary=e.summary or "",
        extracted_modules=e.extracted_modules or "[]",
        extracted_tables=e.extracted_tables or "[]",
        case_count=e.case_count or 0, point_count=e.point_count or 0,
        version=e.version or "", tags=e.tags or "",
        created_at=e.created_at, updated_at=e.updated_at,
        project_name=project_name,
    )


@router.post("/knowledge-base/upload")
async def upload_documents(
    files: List[UploadFile] = File(...),
    project_id: Optional[int] = Form(None),
    db: Session = Depends(get_db),
):
    """上传多个 Word/PDF 文档，自动解析并存入知识库"""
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

            entry = KnowledgeBase(
                project_id=project_id,
                title=os.path.splitext(file.filename)[0],
                source_type="upload",
                source_filename=file.filename,
                raw_content=content,
                summary="",
                extracted_modules=json.dumps(modules, ensure_ascii=False),
                extracted_tables=json.dumps(tables[:5], ensure_ascii=False),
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
                "content": content,
                "modules": modules,
                "tables_count": len(tables),
                "content_length": len(content),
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
    entry = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="知识库条目不存在")
    db.delete(entry)
    db.commit()
    return {"ok": True}


# ============================================================
# AI 对话修改测试点/用例
# ============================================================
@router.post("/ai/chat", response_model=AIChatResponse)
def ai_chat(data: AIChatRequest, db: Session = Depends(get_db)):
    """
    AI 对话接口：根据用户自然语言消息，对测试点或用例进行修改。
    当前使用本地规则引擎解析意图，生成修改建议。
    """
    project = db.query(Project).filter(Project.id == data.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    message = data.message.strip()
    actions = []
    reply_parts = []

    # ---- 意图解析 ----
    msg_lower = message.lower()

    # 1. 修改优先级
    priority_map = {"p0": "P0", "p1": "P1", "p2": "P2", "p3": "P3"}
    priority_change = None
    for k, v in priority_map.items():
        if k in msg_lower and ("优先级" in message or "改为" in message or "改成" in message or "设为" in message):
            priority_change = v
            break

    # 2. 修改严重程度
    severity_map = {"严重": "critical", "高": "high", "中": "medium", "低": "low"}
    severity_change = None
    for k, v in severity_map.items():
        if k in msg_lower and ("严重" in message or "程度" in message):
            severity_change = v
            break

    # 3. 批量修改
    if "全部" in message or "所有" in message or "批量" in message:
        target_cases = []
        if data.target_ids:
            target_cases = db.query(TestCase).filter(TestCase.id.in_(data.target_ids)).all()
        else:
            target_cases = db.query(TestCase).filter(TestCase.project_id == data.project_id).all()

        if not target_cases:
            reply_parts.append("未找到可修改的用例，请先选择用例或确认项目下有用例。")
        else:
            for c in target_cases:
                changes = {}
                if priority_change:
                    changes["priority"] = priority_change
                if severity_change:
                    changes["severity"] = severity_change
                if changes:
                    for k, v in changes.items():
                        if k == "priority":
                            c.priority = Priority(v)
                        elif k == "severity":
                            c.severity = Severity(v)
                    actions.append({"type": "update_case", "id": c.id, "changes": changes})
            if actions:
                db.commit()
                reply_parts.append(f"已批量修改 {len(actions)} 条用例：")
                if priority_change:
                    reply_parts.append(f"- 优先级 → {priority_change}")
                if severity_change:
                    reply_parts.append(f"- 严重程度 → {severity_change}")
            else:
                reply_parts.append(f"未识别到明确的修改指令。你可以说：'把所有用例优先级改为P1'、'将严重程度改为高'等。")

    # 4. 删除用例
    elif "删除" in message and data.target_ids:
        deleted = []
        for tid in data.target_ids:
            c = db.query(TestCase).filter(TestCase.id == tid).first()
            if c:
                deleted.append(c.title)
                db.delete(c)
        if deleted:
            db.commit()
            actions.append({"type": "delete_cases", "ids": data.target_ids})
            reply_parts.append(f"已删除 {len(deleted)} 条用例：{', '.join(deleted[:5])}")
        else:
            reply_parts.append("未找到要删除的用例。")

    # 5. 修改单个用例字段
    elif data.target_ids:
        for tid in data.target_ids[:1]:  # 一次只处理一个
            c = db.query(TestCase).filter(TestCase.id == tid).first()
            if not c:
                continue
            changes = {}
            if priority_change:
                changes["priority"] = priority_change
            if severity_change:
                changes["severity"] = severity_change
            # 修改标题
            title_match = re.search(r'标题[改为改成是：:]\s*[「"](.+?)[」"]', message)
            if not title_match:
                title_match = re.search(r'标题[改为改成是：:]\s*(.+?)(?:[，,。.]|$)', message)
            if title_match:
                new_title = title_match.group(1).strip()
                changes["title"] = new_title
            if changes:
                for k, v in changes.items():
                    if k == "priority":
                        c.priority = Priority(v)
                    elif k == "severity":
                        c.severity = Severity(v)
                    else:
                        setattr(c, k, v)
                db.commit()
                actions.append({"type": "update_case", "id": c.id, "changes": changes})
                reply_parts.append(f"已修改用例「{c.title}」：{json.dumps(changes, ensure_ascii=False)}")
            else:
                reply_parts.append(f"用例「{c.title}」未识别到修改指令。你可以说：'把优先级改为P0'、'标题改为xxx'等。")

    # 6. 新增用例/测试点
    elif "新增" in message or "添加" in message:
        name_match = re.search(r'(?:新增|添加)(?:用例|测试点)[：:]*\s*[「"](.+?)[」"]', message)
        if not name_match:
            name_match = re.search(r'(?:新增|添加)(?:用例|测试点)[：:]*\s*(.+?)(?:[，,。.]|$)', message)
        if name_match:
            new_name = name_match.group(1).strip()
            if "测试点" in message:
                point = TestPoint(project_id=data.project_id, name=new_name, priority=Priority.P2)
                db.add(point)
                db.commit()
                db.refresh(point)
                actions.append({"type": "create_point", "id": point.id, "name": new_name})
                reply_parts.append(f"已新增测试点「{new_name}」(P2)。")
            else:
                case = TestCase(
                    project_id=data.project_id, title=new_name,
                    test_type=TestType.FUNCTIONAL, priority=Priority.P2,
                    severity=Severity.MEDIUM, status=TestCaseStatus.DRAFT,
                )
                db.add(case)
                db.commit()
                db.refresh(case)
                actions.append({"type": "create_case", "id": case.id, "title": new_name})
                reply_parts.append(f"已新增用例「{new_name}」(P2/功能测试)。")
        else:
            reply_parts.append("请说明要新增的内容，如：'新增用例「登录失败重试」'。")

    # 7. 总结/分析
    elif "总结" in message or "分析" in message or "统计" in message:
        cases_count = db.query(TestCase).filter(TestCase.project_id == data.project_id).count()
        points_count = db.query(TestPoint).filter(TestPoint.project_id == data.project_id).count()
        by_priority = {}
        for p in Priority:
            cnt = db.query(TestCase).filter(TestCase.project_id == data.project_id, TestCase.priority == p).count()
            by_priority[p.value] = cnt
        by_type = {}
        for t in TestType:
            cnt = db.query(TestCase).filter(TestCase.project_id == data.project_id, TestCase.test_type == t).count()
            by_type[t.value] = cnt
        reply_parts.append(f"项目「{project.name}」统计：")
        reply_parts.append(f"- 测试点：{points_count} 个")
        reply_parts.append(f"- 用例：{cases_count} 条")
        reply_parts.append(f"- 优先级分布：{json.dumps(by_priority, ensure_ascii=False)}")
        reply_parts.append(f"- 类型分布：{json.dumps(by_type, ensure_ascii=False)}")

    else:
        reply_parts.append(
            "你好！我是 AI 用例助手，支持以下指令：\n"
            "• 修改优先级/严重程度：'把所有用例优先级改为P1'\n"
            "• 修改标题：'把标题改为「新标题」'\n"
            "• 批量删除：'删除选中的用例'\n"
            "• 新增用例/测试点：'新增用例「登录验证」'\n"
            "• 统计分析：'帮我分析项目用例分布'\n"
            "• 生成总结：'总结当前项目测试覆盖情况'"
        )

    return AIChatResponse(
        reply="\n".join(reply_parts) if reply_parts else "请描述你想要的操作。",
        actions=actions,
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
