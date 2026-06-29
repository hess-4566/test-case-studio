# 测试用例生成与管理平台

基于 **test-master skill** 规范搭建的测试用例全生命周期管理平台。

## 功能一览

| 功能 | 说明 |
|------|------|
| **项目管理** | 创建、编辑、删除项目，按项目组织测试点和用例 |
| **用例 CRUD** | 创建、查看、编辑、删除测试用例 |
| **批量操作** | 多选用例批量删除、批量导出 |
| **AI 智能生成** | 上传 PRD/需求文档，AI 自动拆分为树形测试点并生成用例 |
| **知识库** | 上传 Word/PDF 文档，AI 自动提取摘要和功能模块 |
| **筛选搜索** | 按项目、类型、优先级筛选 + 关键词搜索 |
| **导出** | 支持导出 Excel (.xlsx) 格式 |
| **测试点树形管理** | 支持多级测试点，树形展开/折叠 |

---

## 🚀 快速启动

### 前提条件

- Python 3.9+
- 浏览器（Chrome / Edge / Firefox）

### 一键启动

```
双击 start.bat
```

启动后会自动打开浏览器。启动脚本会显示两个访问地址：
- **本机访问**：`http://localhost:8000`
- **局域网访问**：`http://你的IP:8000`

---

## 👥 分享给其他人使用

### 方式一：局域网分享（推荐，最简单）

1. 你的电脑和同事的电脑需要在**同一个局域网**（同一个 WiFi 或同一个有线网络）
2. 你这边双击 `start.bat` 启动服务
3. 启动后终端会显示局域网地址，例如：`http://192.168.1.100:8000`
4. 把这个地址发给同事，同事在浏览器打开即可

> ⚠️ 你的电脑需要一直开着，服务不能关闭。关闭后其他人就无法访问了。

### 方式二：部署到服务器（长期使用）

如果希望长期稳定使用，可以部署到一台内网服务器上：

1. 将整个 `test-case-platform` 文件夹复制到服务器
2. 在服务器上安装 Python 3.9+
3. 双击 `start.bat` 或手动运行：
   ```bash
   cd backend
   pip install -r requirements.txt
   python -m uvicorn main:app --host 0.0.0.0 --port 8000
   ```
4. 其他人通过 `http://服务器IP:8000` 访问

### 方式三：打包成 ZIP 发给同事

将整个 `test-case-platform` 文件夹打包成 ZIP，同事解压后双击 `start.bat` 即可在自己的电脑上使用。

> ⚠️ 注意：每个电脑有自己独立的数据库（SQLite），数据不互通。如需数据共享，请使用方式一或方式二。

---

## 访问地址

- **前端页面**: `http://localhost:8000` 或局域网地址
- **API 文档 (Swagger)**: `http://localhost:8000/docs`
- **API 地址**: `http://localhost:8000/api`

---

## 项目结构

```
test-case-platform/
├── backend/
│   ├── main.py           # FastAPI 应用入口
│   ├── database.py       # 数据库配置 (SQLite)
│   ├── models.py         # 数据模型
│   ├── schemas.py        # Pydantic 校验
│   ├── routes.py         # API 路由
│   ├── ai_service.py     # AI 生成服务
│   └── requirements.txt  # Python 依赖
├── frontend/
│   ├── index.html        # 前端入口
│   ├── app.jsx           # React 应用
│   ├── style.css         # 样式（旧）
│   └── static/
│       ├── style.css     # 样式
│       └── js/           # React/Babel 本地库
├── start.bat             # 一键启动脚本（Windows）
└── README.md
```

---

## AI 生成模式

平台内置 AI 生成模式，上传 Word/PDF 需求文档或直接粘贴 PRD 文本，AI 将：

1. 自动识别功能模块
2. 拆分为树形测试点
3. 为每个测试点生成测试用例
4. 自动汇总到知识库

## 技术栈

- **后端**: Python FastAPI + SQLAlchemy + SQLite
- **前端**: React 18 + Babel Standalone + 原生 CSS
- **导出**: openpyxl (Excel)

## 常见问题

**Q: 启动报错 "未找到 Python"？**
A: 请先安装 Python 3.9+，下载地址：https://www.python.org/downloads/

**Q: 同事访问不到我的地址？**
A: 检查防火墙是否放行了 8000 端口，或尝试关闭 Windows 防火墙。

**Q: 如何备份数据？**
A: 复制 `backend/test_cases.db` 文件即可备份所有数据。
