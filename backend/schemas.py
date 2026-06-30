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
    # 汇总统计
    root_point_count: int = 0        # 根级测试点数
    leaf_point_count: int = 0        # 叶子测试点数
    by_priority: dict = {}           # {P0: n, P1: n, P2: n, P3: n}
    by_status: dict = {}             # {draft: n, active: n, deprecated: n}
    by_type: dict = {}               # {functional: n, performance: n, ...}
    completed_rate: float = 0.0      # 用例完成率（非草稿/废弃的占比）

    model_config = {"from_attributes": True}

# 项目概览汇总（用于用例管理中的项目概览列表）
class ProjectSummary(BaseModel):
    id: int
    name: str
    description: str
    version: str = ""
    owner: str = ""
    status: str = ""
    test_case_count: int = 0
    test_point_count: int = 0
    root_point_count: int = 0
    leaf_point_count: int = 0
    by_priority: dict = {}
    by_status: dict = {}
    by_type: dict = {}
    completed_rate: float = 0.0
    created_at: datetime
    updated_at: Optional[datetime] = None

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
    prd_modules: str = ""  # 关联的PRD功能模块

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
    prd_modules: str = ""  # 关联的PRD功能模块

    model_config = {"from_attributes": True}


# ---------- AI Generation ----------
class AIGenerateRequest(BaseModel):
    project_name: str = Field(..., description="项目名称（用例存放位置）")
    project_description: str = Field("", description="项目描述")
    prd_context: str = Field("", description="PRD/需求文档内容")
    test_types: List[str] = Field(default=["functional"], description="勾选的测试类型列表")
    use_local_engine: bool = Field(default=False, description="是否允许使用本地规则引擎（当LLM不可用时回退）")


class AIGenerateResponse(BaseModel):
    project_id: int
    points: List[TestPointOut] = []
    cases: List[TestCaseOut] = []
    uncovered_modules: List[str] = []  # PRD中未生成用例的功能模块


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
    """知识库创建 —— 支持四维度分类"""
    project_id: Optional[int] = None
    title: str = Field(..., max_length=200)
    # 四维度分类
    knowledge_type: str = "business"  # business/technical/test_asset/quality_feedback
    business_scope: str = ""          # 业务范围/所属子系统
    # 来源信息
    source_type: str = "upload"
    source_filename: str = ""
    source_url: str = ""              # 来源链接（Swagger/需求文档等）
    # 内容存储
    raw_content: str = ""
    summary: str = ""
    extracted_modules: str = "[]"
    extracted_tables: str = "[]"
    key_points: str = "[]"            # JSON: 关键业务规则/约束条件
    # RAG 检索增强
    chunk_count: int = 0
    vector_ready: int = 0             # 0=未向量化, 1=已向量化
    # 质量评估
    quality_score: int = 0            # 知识质量评分 (0-100)
    structure_level: str = "text"     # text/table/tagged/api_spec
    completeness: int = 0             # 内容完整度 (0-100)
    is_deprecated: int = 0            # 0=有效, 1=已过时
    # 关联统计
    case_count: int = 0
    point_count: int = 0
    version: str = ""
    tags: str = ""


class KnowledgeBaseUpdate(BaseModel):
    """知识库更新 —— 支持四维度字段修改"""
    title: Optional[str] = None
    knowledge_type: Optional[str] = None
    business_scope: Optional[str] = None
    source_url: Optional[str] = None
    summary: Optional[str] = None
    raw_content: Optional[str] = None
    extracted_modules: Optional[str] = None
    extracted_tables: Optional[str] = None
    key_points: Optional[str] = None
    chunk_count: Optional[int] = None
    vector_ready: Optional[int] = None
    quality_score: Optional[int] = None
    structure_level: Optional[str] = None
    completeness: Optional[int] = None
    is_deprecated: Optional[int] = None
    case_count: Optional[int] = None
    point_count: Optional[int] = None
    version: Optional[str] = None
    tags: Optional[str] = None


class KnowledgeBaseOut(BaseModel):
    """知识库输出 —— 完整四维度信息"""
    id: int
    project_id: Optional[int] = None
    title: str
    # 四维度分类
    knowledge_type: str
    business_scope: str
    # 来源信息
    source_type: str
    source_filename: str
    source_url: str
    # 内容存储
    raw_content: str
    summary: str
    extracted_modules: str
    extracted_tables: str
    key_points: str
    # RAG 检索增强
    chunk_count: int
    vector_ready: int
    # 质量评估
    quality_score: int
    structure_level: str
    completeness: int
    is_deprecated: int
    # 关联统计
    case_count: int
    point_count: int
    version: str
    tags: str
    # 时间戳
    created_at: datetime
    updated_at: datetime
    project_name: str = ""

    model_config = {"from_attributes": True}


# ---------- 知识库质量统计 ----------
class KnowledgeBaseStats(BaseModel):
    """知识库仪表盘统计数据"""
    total_entries: int = 0
    by_type: dict = {}              # {business: n, technical: n, test_asset: n, quality_feedback: n}
    vectorized_count: int = 0       # 已向量化数量
    avg_quality_score: float = 0.0  # 平均质量评分
    deprecated_count: int = 0       # 已过时数量
    total_chunks: int = 0           # 总切片数
    by_business_scope: dict = {}    # {子系统: n}


# ---------- AI Chat (LLM 驱动的智能对话 + 操作执行) ----------
class AIChatRequest(BaseModel):
    project_id: int
    context: str = ""  # 当前上下文：已有的测试点/用例概要
    message: str       # 用户对话消息
    target_ids: List[int] = Field(default=[], description="要修改的测试点或用例ID列表")
    target_type: str = "case"  # case / point
    provider: str = ""  # 可选：强制指定 provider（codebuddy / deepseek）


class AIChatResponse(BaseModel):
    reply: str
    actions: List[dict] = []  # 已执行的操作列表 [{type: "update_case_priority", count: 5, ...}, ...]
    provider: str = ""  # 当前使用的 provider


# ---------- Export ----------
class ExportRequest(BaseModel):
    case_ids: List[int] = Field(default=[], description="要导出的用例 ID 列表，空则全部导出")
    format: str = Field(default="excel", description="导出格式: excel / csv / markdown")
