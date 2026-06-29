from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


# ---------- Project ----------
class ProjectCreate(BaseModel):
    name: str = Field(..., max_length=100)
    description: str = ""
    tick: str = ""
    test_start_date: str = ""
    release_date: str = ""
    version: str = ""
    owner: str = ""
    status: str = "active"


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    tick: Optional[str] = None
    test_start_date: Optional[str] = None
    release_date: Optional[str] = None
    version: Optional[str] = None
    owner: Optional[str] = None
    status: Optional[str] = None


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    tick: str = ""
    test_start_date: str = ""
    release_date: str = ""
    version: str = ""
    owner: str = ""
    status: str = "active"
    created_at: datetime
    updated_at: Optional[datetime] = None
    test_case_count: int = 0
    test_point_count: int = 0

    model_config = {"from_attributes": True}


# ---------- Test Point (树形) ----------
class TestPointCreate(BaseModel):
    project_id: int
    parent_id: Optional[int] = None
    name: str = Field(..., max_length=200)
    description: str = ""
    priority: str = "P2"
    tags: str = ""


class TestPointUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    tags: Optional[str] = None
    parent_id: Optional[int] = None
    project_id: Optional[int] = None


class TestPointOut(BaseModel):
    id: int
    project_id: int
    parent_id: Optional[int] = None
    name: str
    description: str
    priority: str
    status: str
    tags: str
    sort_order: int = 0
    created_at: datetime
    updated_at: datetime
    project_name: str = ""
    test_case_count: int = 0
    children: List["TestPointOut"] = []

    model_config = {"from_attributes": True}


# ---------- Test Case ----------
class TestCaseCreate(BaseModel):
    project_id: int
    test_point_id: Optional[int] = None
    title: str = Field(..., max_length=200)
    description: str = ""
    preconditions: str = ""
    test_steps: str = "[]"
    test_data: str = ""
    test_type: str = "functional"
    priority: str = "P2"
    severity: str = "medium"
    status: str = "draft"
    tags: str = ""
    author: str = ""
    expected_result: str = ""
    actual_result: str = ""
    notes: str = ""


class TestCaseUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    preconditions: Optional[str] = None
    test_steps: Optional[str] = None
    test_data: Optional[str] = None
    test_type: Optional[str] = None
    priority: Optional[str] = None
    severity: Optional[str] = None
    status: Optional[str] = None
    tags: Optional[str] = None
    author: Optional[str] = None
    expected_result: Optional[str] = None
    actual_result: Optional[str] = None
    notes: Optional[str] = None
    project_id: Optional[int] = None
    test_point_id: Optional[int] = None


class TestCaseOut(BaseModel):
    id: int
    project_id: int
    test_point_id: Optional[int] = None
    title: str
    description: str
    preconditions: str
    test_steps: str
    test_data: str
    test_type: str
    priority: str
    severity: str
    status: str
    tags: str
    author: str
    expected_result: str
    actual_result: str
    notes: str
    created_at: datetime
    updated_at: datetime
    project_name: str = ""
    test_point_name: str = ""

    model_config = {"from_attributes": True}


# ---------- AI Generation ----------
class AIGenerateRequest(BaseModel):
    project_name: str = Field(..., description="项目名称（用例存放位置）")
    project_description: str = Field("", description="项目描述")
    prd_context: str = Field("", description="PRD/需求文档内容")
    test_types: List[str] = Field(default=["functional"], description="勾选的测试类型列表")


class AIGenerateResponse(BaseModel):
    project_id: int
    points: List[TestPointOut] = []
    cases: List[TestCaseOut] = []


# ---------- Test Run ----------
class TestRunOut(BaseModel):
    id: int
    name: str
    status: str
    total: int
    passed: int
    failed: int
    skipped: int
    coverage_pct: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- Stats ----------
class StatsOut(BaseModel):
    total_cases: int
    total_projects: int = 0
    total_test_points: int = 0
    by_type: dict
    by_priority: dict
    by_status: dict


# ---------- Knowledge Base ----------
class KnowledgeBaseCreate(BaseModel):
    project_id: Optional[int] = None
    title: str = Field(..., max_length=200)
    source_type: str = "upload"
    source_filename: str = ""
    raw_content: str = ""
    summary: str = ""
    extracted_modules: str = "[]"
    extracted_tables: str = "[]"
    case_count: int = 0
    point_count: int = 0
    version: str = ""
    tags: str = ""


class KnowledgeBaseUpdate(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    extracted_modules: Optional[str] = None
    extracted_tables: Optional[str] = None
    case_count: Optional[int] = None
    point_count: Optional[int] = None
    version: Optional[str] = None
    tags: Optional[str] = None


class KnowledgeBaseOut(BaseModel):
    id: int
    project_id: Optional[int] = None
    title: str
    source_type: str
    source_filename: str
    raw_content: str
    summary: str
    extracted_modules: str
    extracted_tables: str
    case_count: int
    point_count: int
    version: str
    tags: str
    created_at: datetime
    updated_at: datetime
    project_name: str = ""

    model_config = {"from_attributes": True}


# ---------- AI Chat (用例修改对话) ----------
class AIChatRequest(BaseModel):
    project_id: int
    context: str = ""  # 当前上下文：已有的测试点/用例概要
    message: str       # 用户对话消息
    target_ids: List[int] = Field(default=[], description="要修改的测试点或用例ID列表")
    target_type: str = "case"  # case / point


class AIChatResponse(BaseModel):
    reply: str
    actions: List[dict] = []  # 建议的操作列表 [{type: "update_case", id: 1, changes: {}}, ...]


# ---------- Export ----------
class ExportRequest(BaseModel):
    case_ids: List[int] = Field(default=[], description="要导出的用例 ID 列表，空则全部导出")
    format: str = Field(default="excel", description="导出格式: excel / csv / markdown")
