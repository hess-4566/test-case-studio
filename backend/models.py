from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Enum as SAEnum, ForeignKey
from sqlalchemy.orm import relationship
import enum

from database import Base


class TestType(str, enum.Enum):
    FUNCTIONAL = "functional"
    PERFORMANCE = "performance"
    SECURITY = "security"
    INTEGRATION = "integration"
    E2E = "e2e"
    USABILITY = "usability"
    ACCESSIBILITY = "accessibility"
    EXPLORATORY = "exploratory"


class Priority(str, enum.Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class Severity(str, enum.Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TestCaseStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class Project(Base):
    """项目 —— 替代原来的 Module，作为测试点和用例的顶层容器"""
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, unique=True)
    description = Column(String(500), default="")
    tick = Column(String(200), default="")            # 所属 Tick（如 2025Q1、Sprint25 等）
    test_start_date = Column(String(20), default="")   # 提测时间
    release_date = Column(String(20), default="")      # 上线时间
    version = Column(String(50), default="")           # 版本号
    owner = Column(String(100), default="")            # 负责人
    status = Column(String(20), default="active")      # 项目状态: active/archived/completed
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    test_points = relationship("TestPoint", back_populates="project", cascade="all, delete-orphan")
    test_cases = relationship("TestCase", back_populates="project", cascade="all, delete-orphan")


class TestPoint(Base):
    """测试点 —— 树形结构（支持父子层级），作为项目与用例之间的中间层级"""
    __tablename__ = "test_points"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    parent_id = Column(Integer, ForeignKey("test_points.id"), nullable=True)  # 树形父节点
    name = Column(String(200), nullable=False)
    description = Column(Text, default="")
    priority = Column(SAEnum(Priority), default=Priority.P2)
    status = Column(String(20), default="draft")
    tags = Column(String(500), default="")
    sort_order = Column(Integer, default=0)  # 同级排序
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("Project", back_populates="test_points")
    parent = relationship("TestPoint", remote_side=[id], backref="children")
    test_cases = relationship("TestCase", back_populates="test_point", cascade="all, delete-orphan")


class TestCase(Base):
    __tablename__ = "test_cases"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    test_point_id = Column(Integer, ForeignKey("test_points.id"), nullable=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    preconditions = Column(Text, default="")
    test_steps = Column(Text, default="")          # JSON: [{step, expected}]
    test_data = Column(Text, default="")
    test_type = Column(SAEnum(TestType), default=TestType.FUNCTIONAL)
    priority = Column(SAEnum(Priority), default=Priority.P2)
    severity = Column(SAEnum(Severity), default=Severity.MEDIUM)
    status = Column(SAEnum(TestCaseStatus), default=TestCaseStatus.DRAFT)
    sort_order = Column(Integer, default=0)  # 同级排序
    tags = Column(String(500), default="")
    author = Column(String(100), default="")
    expected_result = Column(Text, default="")
    actual_result = Column(Text, default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("Project", back_populates="test_cases")
    test_point = relationship("TestPoint", back_populates="test_cases")


class TestRun(Base):
    __tablename__ = "test_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    status = Column(String(20), default="pending")
    total = Column(Integer, default=0)
    passed = Column(Integer, default=0)
    failed = Column(Integer, default=0)
    skipped = Column(Integer, default=0)
    coverage_pct = Column(Integer, default=0)
    report = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class KnowledgeType(str, enum.Enum):
    """知识库四维度分类 —— 按内容构成划分"""
    BUSINESS = "business"          # 业务知识层：PRD、用户故事、业务流程图、术语表
    TECHNICAL = "technical"        # 技术规范层：接口文档、数据库表结构、系统架构图
    TEST_ASSET = "test_asset"      # 测试资产层：历史用例库、边界值规则库、异常场景库
    QUALITY_FEEDBACK = "quality_feedback"  # 质量反馈层：历史缺陷库、线上故障报告


class KnowledgeBase(Base):
    """
    知识库 —— AI 的"业务大脑"和"上下文依据"
    
    通过 RAG（检索增强生成）技术，将结构化的业务逻辑、技术规范和历史资产
    进行向量化存储与检索，为 AI 模型提供生成测试用例所需的精准、实时、
    非参数化的外部知识支撑体系。
    
    四维度分类：
    1. 业务知识层 (business)：PRD、用户故事、业务流程图、术语表
    2. 技术规范层 (technical)：接口文档、数据库表结构、系统架构图
    3. 测试资产层 (test_asset)：历史用例库、边界值规则库、异常场景库
    4. 质量反馈层 (quality_feedback)：历史缺陷库、线上故障报告
    """
    __tablename__ = "knowledge_base"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    title = Column(String(200), nullable=False)
    
    # === 四维度分类 ===
    knowledge_type = Column(SAEnum(KnowledgeType), default=KnowledgeType.BUSINESS)  # 知识类型（四维度）
    business_scope = Column(String(200), default="")   # 业务范围/所属子系统（如"公告系统""订单系统"）
    
    # === 来源信息 ===
    source_type = Column(String(50), default="upload")  # upload / ai_summary / manual
    source_filename = Column(String(300), default="")   # 原始文件名
    source_url = Column(String(500), default="")        # 来源链接（如Swagger地址、需求文档链接）
    
    # === 内容存储 ===
    raw_content = Column(Text, default="")               # 原始解析内容
    summary = Column(Text, default="")                   # AI 总结
    extracted_modules = Column(Text, default="")         # JSON: 提取的功能模块列表
    extracted_tables = Column(Text, default="")          # JSON: 提取的表格数据
    key_points = Column(Text, default="")                # JSON: 关键业务规则/约束条件列表
    
    # === RAG 检索增强 ===
    chunk_count = Column(Integer, default=0)             # 文档切片数量
    vector_ready = Column(Integer, default=0)            # 是否已向量化: 0=未处理, 1=已处理
    
    # === 质量评估 ===
    quality_score = Column(Integer, default=0)           # 知识质量评分 (0-100)
    structure_level = Column(String(20), default="text") # 结构化程度: text/table/tagged/api_spec
    completeness = Column(Integer, default=0)            # 内容完整度 (0-100)
    is_deprecated = Column(Integer, default=0)           # 是否已过时: 0=有效, 1=已过时
    
    # === 关联统计 ===
    case_count = Column(Integer, default=0)              # 关联用例数
    point_count = Column(Integer, default=0)             # 关联测试点数
    version = Column(String(50), default="")             # 版本标记（随需求变更更新）
    tags = Column(String(500), default="")               # 标签（逗号分隔）
    
    # === 时间戳 ===
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("Project", backref="knowledge_entries")
