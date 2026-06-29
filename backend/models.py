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


class KnowledgeBase(Base):
    """知识库 —— 存储需求文档解析结果、AI 生成总结、版本积累"""
    __tablename__ = "knowledge_base"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    title = Column(String(200), nullable=False)
    source_type = Column(String(50), default="upload")  # upload / ai_summary / manual
    source_filename = Column(String(300), default="")   # 原始文件名
    raw_content = Column(Text, default="")               # 原始解析内容
    summary = Column(Text, default="")                   # AI 总结
    extracted_modules = Column(Text, default="")         # JSON: 提取的功能模块列表
    extracted_tables = Column(Text, default="")          # JSON: 提取的表格数据
    case_count = Column(Integer, default=0)              # 关联用例数
    point_count = Column(Integer, default=0)             # 关联测试点数
    version = Column(String(50), default="")             # 版本标记
    tags = Column(String(500), default="")               # 标签
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("Project", backref="knowledge_entries")
