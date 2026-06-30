const { useState, useEffect, useCallback, useRef } = React;
const API = "/api";

// ============================================================
// API 工具
// ============================================================
const api = {
  get: (url) => fetch(API + url).then(r => r.json()),
  post: (url, data) => fetch(API + url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }).then(r => r.json()),
  put: (url, data) => fetch(API + url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }).then(r => r.json()),
  del: (url) => fetch(API + url, { method: "DELETE" }).then(r => r.json()),
  postBatch: (url, data) => fetch(API + url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
  getExportExcel: (data) => fetch(API + "/export/excel", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
  getExportMd: (data) => fetch(API + "/export/markdown", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
};

// ============================================================
// Toast 组件
// ============================================================
function Toast({ toasts }) {
  return React.createElement("div", { className: "toast-container" },
    toasts.map(t => React.createElement("div", { key: t.id, className: `toast toast-${t.type}` }, t.message))
  );
}

// ============================================================
// 确认弹窗
// ============================================================
function ConfirmDialog({ title, message, warn, onConfirm, onCancel }) {
  return React.createElement("div", { className: "modal-overlay", onClick: onCancel },
    React.createElement("div", { className: "modal", style: { maxWidth: 420 }, onClick: e => e.stopPropagation() },
      React.createElement("div", { className: "modal-header" },
        React.createElement("h2", null, title),
        React.createElement("button", { className: "modal-close", onClick: onCancel }, "\u2715")
      ),
      React.createElement("div", { className: "modal-body" },
        React.createElement("div", { className: "confirm-content" },
          React.createElement("p", null, message),
          warn && React.createElement("p", { className: "warn" }, warn)
        )
      ),
      React.createElement("div", { className: "modal-footer" },
        React.createElement("button", { className: "btn btn-outline", onClick: onCancel }, "取消"),
        React.createElement("button", { className: "btn btn-danger", onClick: onConfirm }, "确认")
      )
    )
  );
}

// ============================================================
// 用例表单（新增/编辑）
// ============================================================
function CaseForm({ initial, modules, onSave, onClose }) {
  const [form, setForm] = useState(initial || {
    module_id: modules[0]?.id || 0, title: "", description: "", preconditions: "",
    test_steps: "[]", test_data: "", test_type: "functional", priority: "P2",
    severity: "medium", status: "draft", tags: "", expected_result: "", actual_result: "", notes: ""
  });
  const [steps, setSteps] = useState(() => {
    try { const s = JSON.parse(initial?.test_steps || "[]"); return s.length ? s : [{ step: 1, action: "", expected: "" }]; }
    catch { return [{ step: 1, action: "", expected: "" }]; }
  });

  const addStep = () => setSteps([...steps, { step: steps.length + 1, action: "", expected: "" }]);
  const removeStep = (i) => setSteps(steps.filter((_, idx) => idx !== i).map((s, idx) => ({ ...s, step: idx + 1 })));
  const updateStep = (i, field, val) => {
    const ns = [...steps]; ns[i] = { ...ns[i], [field]: val }; setSteps(ns);
  };

  const handleSubmit = () => {
    if (!form.title.trim()) { alert("请输入用例标题"); return; }
    if (!form.module_id) { alert("请选择模块"); return; }
    onSave({ ...form, test_steps: JSON.stringify(steps) });
  };

  const set = (k, v) => setForm({ ...form, [k]: v });

  return React.createElement("div", { className: "modal-overlay", onClick: onClose },
    React.createElement("div", { className: "modal", onClick: e => e.stopPropagation() },
      React.createElement("div", { className: "modal-header" },
        React.createElement("h2", null, initial?.id ? "编辑测试用例" : "新增测试用例"),
        React.createElement("button", { className: "modal-close", onClick: onClose }, "\u2715")
      ),
      React.createElement("div", { className: "modal-body" },
        React.createElement("div", { className: "form-row" },
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "所属模块 *"),
            React.createElement("select", { value: form.module_id, onChange: e => set("module_id", parseInt(e.target.value)) },
              modules.map(m => React.createElement("option", { key: m.id, value: m.id }, m.name))
            )
          ),
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "测试类型"),
            React.createElement("select", { value: form.test_type, onChange: e => set("test_type", e.target.value) },
              ["functional", "integration", "e2e", "performance", "security", "usability", "accessibility", "exploratory"].map(t =>
                React.createElement("option", { key: t, value: t }, t)
              )
            )
          )
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "用例标题 *"),
          React.createElement("input", { value: form.title, onChange: e => set("title", e.target.value), placeholder: "如：管理员可删除已停用的任务模板" })
        ),
        React.createElement("div", { className: "form-row" },
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "优先级"),
            React.createElement("select", { value: form.priority, onChange: e => set("priority", e.target.value) },
              ["P0", "P1", "P2", "P3"].map(p => React.createElement("option", { key: p, value: p }, p))
            )
          ),
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "严重程度"),
            React.createElement("select", { value: form.severity, onChange: e => set("severity", e.target.value) },
              ["critical", "high", "medium", "low"].map(s => React.createElement("option", { key: s, value: s }, s))
            )
          ),
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "状态"),
            React.createElement("select", { value: form.status, onChange: e => set("status", e.target.value) },
              ["draft", "active", "deprecated"].map(s => React.createElement("option", { key: s, value: s }, s))
            )
          )
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "描述"),
          React.createElement("textarea", { value: form.description, onChange: e => set("description", e.target.value), placeholder: "用例的详细描述" })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "前置条件"),
          React.createElement("textarea", { value: form.preconditions, onChange: e => set("preconditions", e.target.value), placeholder: "如：已登录管理员账号，存在一条停用状态的模板" })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "测试步骤"),
          ...steps.map((s, i) =>
            React.createElement("div", { className: "step-row", key: i },
              React.createElement("span", null, s.step),
              React.createElement("input", { placeholder: "操作描述", value: s.action, onChange: e => updateStep(i, "action", e.target.value) }),
              React.createElement("input", { placeholder: "预期结果", value: s.expected, onChange: e => updateStep(i, "expected", e.target.value) }),
              React.createElement("button", { onClick: () => removeStep(i), title: "删除" }, "\u2715")
            )
          ),
          React.createElement("button", { className: "btn btn-outline btn-sm", onClick: addStep, style: { marginTop: 4 } }, "+ 添加步骤")
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "测试数据"),
          React.createElement("textarea", { value: form.test_data, onChange: e => set("test_data", e.target.value), placeholder: "测试所需的数据说明" })
        ),
        React.createElement("div", { className: "form-row" },
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "标签（逗号分隔）"),
            React.createElement("input", { value: form.tags, onChange: e => set("tags", e.target.value), placeholder: "如：登录,权限,回归" })
          ),
          React.createElement("div", { className: "form-group" },
            React.createElement("label", null, "作者"),
            React.createElement("input", { value: form.author || "", onChange: e => set("author", e.target.value) })
          )
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "预期结果"),
          React.createElement("textarea", { value: form.expected_result, onChange: e => set("expected_result", e.target.value), placeholder: "最终预期结果" })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "实际结果"),
          React.createElement("textarea", { value: form.actual_result, onChange: e => set("actual_result", e.target.value), placeholder: "执行后填写" })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "备注"),
          React.createElement("textarea", { value: form.notes, onChange: e => set("notes", e.target.value) })
        )
      ),
      React.createElement("div", { className: "modal-footer" },
        React.createElement("button", { className: "btn btn-outline", onClick: onClose }, "取消"),
        React.createElement("button", { className: "btn btn-primary", onClick: handleSubmit }, "保存")
      )
    )
  );
}

// ============================================================
// 详情查看
// ============================================================
function CaseDetail({ item, onClose }) {
  const steps = (() => { try { return JSON.parse(item.test_steps || "[]"); } catch { return []; } })();
  return React.createElement("div", { className: "modal-overlay", onClick: onClose },
    React.createElement("div", { className: "modal", onClick: e => e.stopPropagation() },
      React.createElement("div", { className: "modal-header" },
        React.createElement("h2", null, item.title),
        React.createElement("button", { className: "modal-close", onClick: onClose }, "\u2715")
      ),
      React.createElement("div", { className: "modal-body" },
        React.createElement("div", { style: { display: "flex", gap: 8, marginBottom: 16 } },
          React.createElement("span", { className: `badge badge-${item.priority?.toLowerCase()}` }, item.priority),
          React.createElement("span", { className: `badge badge-${item.severity}` }, item.severity),
          React.createElement("span", { className: `badge badge-${item.status}` }, item.status),
          React.createElement("span", { className: "badge", style: { background: "#eef2ff", color: "#4f46e5" } }, item.test_type)
        ),
        React.createElement("div", { className: "detail-grid" },
          React.createElement("div", { className: "detail-item" },
            React.createElement("div", { className: "detail-label" }, "模块"),
            React.createElement("div", { className: "detail-value" }, item.module_name)
          ),
          React.createElement("div", { className: "detail-item" },
            React.createElement("div", { className: "detail-label" }, "作者"),
            React.createElement("div", { className: "detail-value" }, item.author || "-")
          ),
          React.createElement("div", { className: "detail-item" },
            React.createElement("div", { className: "detail-label" }, "标签"),
            React.createElement("div", { className: "detail-value" }, item.tags || "-")
          )
        ),
        item.description && React.createElement("div", { className: "detail-item full" },
          React.createElement("div", { className: "detail-label" }, "描述"),
          React.createElement("div", { className: "detail-value" }, item.description)
        ),
        item.preconditions && React.createElement("div", { className: "detail-item full" },
          React.createElement("div", { className: "detail-label" }, "前置条件"),
          React.createElement("div", { className: "detail-value" }, item.preconditions)
        ),
        steps.length > 0 && React.createElement("div", { className: "detail-item full" },
          React.createElement("div", { className: "detail-label" }, "测试步骤"),
          React.createElement("ul", { className: "steps-list" },
            steps.map(s => React.createElement("li", { key: s.step },
              React.createElement("div", { className: "step-num" }, `步骤 ${s.step}`),
              React.createElement("div", { className: "step-action" }, s.action),
              React.createElement("div", { className: "step-expect" }, `预期：${s.expected}`)
            ))
          )
        ),
        item.expected_result && React.createElement("div", { className: "detail-item full" },
          React.createElement("div", { className: "detail-label" }, "预期结果"),
          React.createElement("div", { className: "detail-value" }, item.expected_result)
        ),
        item.notes && React.createElement("div", { className: "detail-item full" },
          React.createElement("div", { className: "detail-label" }, "备注"),
          React.createElement("div", { className: "detail-value" }, item.notes)
        )
      ),
      React.createElement("div", { className: "modal-footer" },
        React.createElement("button", { className: "btn btn-outline", onClick: onClose }, "关闭")
      )
    )
  );
}

// ============================================================
// 主应用
// ============================================================
function App() {
  const [tab, setTab] = useState("cases"); // cases | ai | modules
  const [cases, setCases] = useState([]);
  const [modules, setModules] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(false);
  const [toasts, setToasts] = useState([]);
  const [selected, setSelected] = useState(new Set());

  // Filters
  const [fModule, setFModule] = useState("");
  const [fType, setFType] = useState("");
  const [fPriority, setFPriority] = useState("");
  const [fSearch, setFSearch] = useState("");

  // Modals
  const [showForm, setShowForm] = useState(false);
  const [editingCase, setEditingCase] = useState(null);
  const [showDetail, setShowDetail] = useState(null);
  const [showConfirm, setShowConfirm] = useState(null);

  // AI
  const [aiModule, setAiModule] = useState("");
  const [aiDesc, setAiDesc] = useState("");
  const [aiPRD, setAiPRD] = useState("");
  const [aiTypes, setAiTypes] = useState(["functional"]);
  const [aiCount, setAiCount] = useState(8);
  const [aiGenerating, setAiGenerating] = useState(false);
  const [aiMode, setAiMode] = useState("");
  const [aiProvider, setAiProvider] = useState(""); // 当前 AI 提供者：local/codebuddy/deepseek
  const [showLocalFallback, setShowLocalFallback] = useState(null); // 回退到本地引擎确认弹窗

  const addToast = useCallback((message, type = "success") => {
    const id = Date.now();
    setToasts(t => [...t, { id, message, type }]);
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), 3000);
  }, []);

  // 加载数据
  const loadCases = useCallback(async () => {
    setLoading(true);
    const params = new URLSearchParams();
    if (fModule) params.set("module_id", fModule);
    if (fType) params.set("test_type", fType);
    if (fPriority) params.set("priority", fPriority);
    if (fSearch) params.set("search", fSearch);
    try {
      const data = await api.get("/cases?" + params.toString());
      setCases(data);
    } catch (e) { addToast("加载用例失败: " + e.message, "error"); }
    setLoading(false);
  }, [fModule, fType, fPriority, fSearch, addToast]);

  const loadModules = useCallback(async () => {
    try { setModules(await api.get("/modules")); } catch {}
  }, []);

  const loadStats = useCallback(async () => {
    try { setStats(await api.get("/stats")); } catch {}
  }, []);

  const loadAiStatus = useCallback(async () => {
    try { const s = await api.get("/ai/status"); setAiMode(s.mode); setAiProvider(s.current_provider || ""); } catch {}
  }, []);

  useEffect(() => { loadCases(); loadModules(); loadStats(); loadAiStatus(); }, [loadCases]);

  // 用例操作
  const handleSave = async (form) => {
    try {
      if (editingCase?.id) {
        await api.put(`/cases/${editingCase.id}`, form);
        addToast("用例已更新");
      } else {
        await api.post("/cases", form);
        addToast("用例已创建");
      }
      setShowForm(false); setEditingCase(null);
      loadCases(); loadStats(); loadModules();
    } catch (e) { addToast("保存失败: " + e.message, "error"); }
  };

  const handleDelete = async (id) => {
    try {
      await api.del(`/cases/${id}`);
      addToast("用例已删除");
      setShowConfirm(null);
      loadCases(); loadStats();
    } catch (e) { addToast("删除失败", "error"); }
  };

  const handleBatchDelete = async () => {
    if (selected.size === 0) return;
    try {
      await api.postBatch("/cases/batch-delete", Array.from(selected));
      addToast(`已删除 ${selected.size} 条用例`);
      setSelected(new Set());
      setShowConfirm(null);
      loadCases(); loadStats();
    } catch (e) { addToast("批量删除失败", "error"); }
  };

  const toggleSelect = (id) => {
    const ns = new Set(selected);
    ns.has(id) ? ns.delete(id) : ns.add(id);
    setSelected(ns);
  };

  const toggleAll = () => {
    if (selected.size === cases.length) setSelected(new Set());
    else setSelected(new Set(cases.map(c => c.id)));
  };

  // AI 生成
  const handleAIGenerate = async (forceLocal = false) => {
    if (!aiModule.trim()) { addToast("请输入项目名称", "error"); return; }
    setAiGenerating(true);
    const useLocal = forceLocal || aiProvider === "local";
    try {
      const result = await api.post("/ai/generate", {
        project_name: aiModule,
        project_description: aiDesc,
        prd_context: aiPRD,
        test_types: aiTypes,
        count: aiCount,
        use_local_engine: useLocal,
      });
      addToast(`AI 已生成 ${result.cases.length} 条用例！`);
      loadCases(); loadStats(); loadModules();
    } catch (e) {
      const errMsg = e.message || String(e);
      // 如果是 LLM 模式且失败，询问用户是否回退到本地引擎
      if (!useLocal && aiProvider !== "local") {
        setShowLocalFallback({
          title: "AI 生成失败",
          message: `LLM (${aiProvider}) 生成失败：${errMsg}`,
          warn: "是否改用本地规则引擎重试？本地引擎基于规则模板生成，不需要 API Key。",
          onConfirm: () => {
            setShowLocalFallback(null);
            handleAIGenerate(true); // 强制使用本地引擎
          },
          onCancel: () => setShowLocalFallback(null),
        });
      } else {
        addToast("AI 生成失败: " + errMsg, "error");
      }
    }
    setAiGenerating(false);
  };

  const handleExportExcel = async () => {
    try {
      const resp = await api.getExportExcel({ case_ids: selected.size ? Array.from(selected) : [], format: "excel" });
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = "test_cases.xlsx"; a.click();
      URL.revokeObjectURL(url);
      addToast("导出成功");
    } catch (e) { addToast("导出失败", "error"); }
  };

  const handleExportMd = async () => {
    try {
      const resp = await api.getExportMd({ case_ids: selected.size ? Array.from(selected) : [], format: "markdown" });
      const text = await resp.text();
      const blob = new Blob([text], { type: "text/markdown" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = "test_cases.md"; a.click();
      URL.revokeObjectURL(url);
      addToast("导出成功");
    } catch (e) { addToast("导出失败", "error"); }
  };

  // ============================================================
  // 渲染：统计面板
  // ============================================================
  const renderStats = () => {
    if (!stats) return null;
    return React.createElement("div", { className: "stats-grid" },
      React.createElement("div", { className: "stat-card" },
        React.createElement("h3", null, "总用例数"),
        React.createElement("div", { className: "value" }, stats.total_cases)
      ),
      React.createElement("div", { className: "stat-card" },
        React.createElement("h3", null, "模块数"),
        React.createElement("div", { className: "value" }, stats.total_modules)
      ),
      React.createElement("div", { className: "stat-card" },
        React.createElement("h3", null, "P0/P1 用例"),
        React.createElement("div", { className: "value" }, (stats.by_priority?.P0 || 0) + (stats.by_priority?.P1 || 0)),
        React.createElement("div", { className: "sub" }, `P0: ${stats.by_priority?.P0 || 0} | P1: ${stats.by_priority?.P1 || 0}`)
      ),
      React.createElement("div", { className: "stat-card" },
        React.createElement("h3", null, "活跃用例"),
        React.createElement("div", { className: "value" }, stats.by_status?.active || 0),
        React.createElement("div", { className: "sub" }, `草稿: ${stats.by_status?.draft || 0} | 废弃: ${stats.by_status?.deprecated || 0}`)
      )
    );
  };

  // ============================================================
  // 渲染：AI 面板
  // ============================================================
  const renderAIPanel = () => {
    const modeLabel = aiProvider === "local" ? "本地规则引擎" : aiProvider === "codebuddy" ? "CodeBuddy (LLM)" : aiProvider === "deepseek" ? "DeepSeek (LLM)" : "选择 AI 模式";
    return React.createElement("div", { className: "ai-panel" },
      React.createElement("h3", null, "\u2728 AI 智能生成测试用例"),
      React.createElement("p", null, `基于 test-master skill 规范自动生成高质量用例。当前模式：${modeLabel}`),
      React.createElement("div", { className: "ai-form" },
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "AI 生成模式 *"),
          React.createElement("select", { value: aiProvider, onChange: e => setAiProvider(e.target.value) },
            React.createElement("option", { value: "" }, "-- 请选择生成模式 --"),
            React.createElement("option", { value: "local" }, "本地规则引擎（无需 API Key）"),
            React.createElement("option", { value: "codebuddy" }, "CodeBuddy LLM（需配置 API Key）"),
            React.createElement("option", { value: "deepseek" }, "DeepSeek LLM（需配置 API Key）")
          ),
          React.createElement("div", { style: { fontSize: 12, color: "var(--gray-500)", marginTop: 4 } },
            aiProvider === "local"
              ? "使用本地规则模板生成测试点和用例，无需联网或 API Key。"
              : aiProvider
                ? "使用 LLM AI 生成高质量测试点和用例。LLM 模式下不会自动回退到本地引擎。"
                : "请先选择一种 AI 生成模式"
          )
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "项目名称 *"),
          React.createElement("input", { value: aiModule, onChange: e => setAiModule(e.target.value), placeholder: "如：任务模板配置" })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "生成数量"),
          React.createElement("input", { type: "number", min: 1, max: 20, value: aiCount, onChange: e => setAiCount(parseInt(e.target.value) || 8) })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "项目描述"),
          React.createElement("input", { value: aiDesc, onChange: e => setAiDesc(e.target.value), placeholder: "简要描述项目功能" })
        ),
        React.createElement("div", { className: "form-group" },
          React.createElement("label", null, "测试类型"),
          React.createElement("div", { className: "checkbox-group" },
            ["functional", "integration", "e2e", "performance", "security"].map(t =>
              React.createElement("label", { key: t },
                React.createElement("input", {
                  type: "checkbox", checked: aiTypes.includes(t),
                  onChange: e => e.target.checked ? setAiTypes([...aiTypes, t]) : setAiTypes(aiTypes.filter(x => x !== t))
                }),
                t
              )
            )
          )
        ),
        React.createElement("div", { className: "form-group full" },
          React.createElement("label", null, "PRD / 需求上下文（粘贴需求文档内容以生成更精准的用例）"),
          React.createElement("textarea", { value: aiPRD, onChange: e => setAiPRD(e.target.value), placeholder: "粘贴 PRD 内容、功能描述、验收条件等..." })
        ),
        React.createElement("div", { className: "full", style: { display: "flex", gap: 12 } },
          React.createElement("button", {
            className: "btn btn-primary",
            onClick: () => handleAIGenerate(false),
            disabled: aiGenerating || !aiProvider
          },
            aiGenerating ? "\u23F3 生成中..." : "\u2728 生成用例"
          ),
          React.createElement("span", { style: { fontSize: 12, color: "var(--gray-500)", alignSelf: "center" } },
            !aiProvider ? "请先选择 AI 生成模式" : aiProvider === "local" ? "本地引擎：基于规则模板生成" : `${aiProvider.toUpperCase()}：AI 智能生成（需配置 API Key）`
          )
        )
      )
    );
  };

  // ============================================================
  // 渲染：模块管理
  // ============================================================
  const [newModuleName, setNewModuleName] = useState("");
  const [newModuleDesc, setNewModuleDesc] = useState("");

  const handleCreateModule = async () => {
    if (!newModuleName.trim()) return;
    try {
      await api.post("/modules", { name: newModuleName, description: newModuleDesc });
      addToast("模块已创建");
      setNewModuleName(""); setNewModuleDesc("");
      loadModules();
    } catch (e) { addToast("创建失败: " + e.message, "error"); }
  };

  const handleDeleteModule = async (id) => {
    try {
      await api.del(`/modules/${id}`);
      addToast("模块已删除");
      loadModules(); loadStats();
    } catch (e) { addToast("删除失败: " + e.message, "error"); }
  };

  const renderModules = () => {
    return React.createElement("div", null,
      React.createElement("div", { className: "toolbar" },
        React.createElement("input", { value: newModuleName, onChange: e => setNewModuleName(e.target.value), placeholder: "新模块名称", style: { minWidth: 200 } }),
        React.createElement("input", { value: newModuleDesc, onChange: e => setNewModuleDesc(e.target.value), placeholder: "模块描述（可选）", style: { minWidth: 300 } }),
        React.createElement("button", { className: "btn btn-primary", onClick: handleCreateModule }, "+ 创建模块")
      ),
      React.createElement("div", { className: "table-wrapper" },
        React.createElement("table", null,
          React.createElement("thead", null,
            React.createElement("tr", null,
              React.createElement("th", null, "ID"),
              React.createElement("th", null, "名称"),
              React.createElement("th", null, "描述"),
              React.createElement("th", null, "用例数"),
              React.createElement("th", null, "创建时间"),
              React.createElement("th", null, "操作")
            )
          ),
          React.createElement("tbody", null,
            modules.length === 0
              ? React.createElement("tr", null, React.createElement("td", { colSpan: 6, style: { textAlign: "center", padding: 40, color: "var(--gray-400)" } }, "暂无模块"))
              : modules.map(m => React.createElement("tr", { key: m.id },
                  React.createElement("td", null, m.id),
                  React.createElement("td", null, React.createElement("strong", null, m.name)),
                  React.createElement("td", null, m.description || "-"),
                  React.createElement("td", null, m.test_case_count),
                  React.createElement("td", null, m.created_at ? new Date(m.created_at).toLocaleDateString("zh-CN") : "-"),
                  React.createElement("td", null,
                    React.createElement("button", { className: "btn btn-outline btn-sm", onClick: () => { setFModule(m.id); setTab("cases"); } }, "查看用例"),
                    " ",
                    React.createElement("button", { className: "btn btn-danger btn-sm", onClick: () => setShowConfirm({ type: "module", id: m.id, name: m.name }) }, "删除")
                  )
                ))
          )
        )
      )
    );
  };

  // ============================================================
  // 渲染：用例列表
  // ============================================================
  const renderCases = () => {
    return React.createElement("div", null,
      React.createElement("div", { className: "toolbar" },
        React.createElement("input", { placeholder: "搜索标题...", value: fSearch, onChange: e => setFSearch(e.target.value) }),
        React.createElement("select", { value: fModule, onChange: e => setFModule(e.target.value) },
          React.createElement("option", { value: "" }, "全部模块"),
          modules.map(m => React.createElement("option", { key: m.id, value: m.id }, m.name))
        ),
        React.createElement("select", { value: fType, onChange: e => setFType(e.target.value) },
          React.createElement("option", { value: "" }, "全部类型"),
          ["functional", "integration", "e2e", "performance", "security", "usability", "accessibility", "exploratory"].map(t =>
            React.createElement("option", { key: t, value: t }, t)
          )
        ),
        React.createElement("select", { value: fPriority, onChange: e => setFPriority(e.target.value) },
          React.createElement("option", { value: "" }, "全部优先级"),
          ["P0", "P1", "P2", "P3"].map(p => React.createElement("option", { key: p, value: p }, p))
        ),
        React.createElement("div", { className: "spacer" }),
        selected.size > 0 && React.createElement("button", { className: "btn btn-danger btn-sm", onClick: () => setShowConfirm({ type: "batch" }) },
          `删除选中 (${selected.size})`
        ),
        React.createElement("button", { className: "btn btn-outline btn-sm", onClick: handleExportMd }, "\u2193 MD"),
        React.createElement("button", { className: "btn btn-outline btn-sm", onClick: handleExportExcel }, "\u2193 Excel"),
        React.createElement("button", { className: "btn btn-primary", onClick: () => { setEditingCase(null); setShowForm(true); } }, "+ 新增用例")
      ),
      React.createElement("div", { className: "table-wrapper", style: { overflowX: "auto" } },
        React.createElement("table", null,
          React.createElement("thead", null,
            React.createElement("tr", null,
              React.createElement("th", null,
                React.createElement("input", { type: "checkbox", checked: selected.size === cases.length && cases.length > 0, onChange: toggleAll })
              ),
              React.createElement("th", null, "ID"),
              React.createElement("th", null, "标题"),
              React.createElement("th", null, "模块"),
              React.createElement("th", null, "类型"),
              React.createElement("th", null, "优先级"),
              React.createElement("th", null, "严重程度"),
              React.createElement("th", null, "状态"),
              React.createElement("th", null, "标签"),
              React.createElement("th", null, "作者"),
              React.createElement("th", null, "更新时间"),
              React.createElement("th", null, "操作")
            )
          ),
          React.createElement("tbody", null,
            loading
              ? React.createElement("tr", null, React.createElement("td", { colSpan: 12, style: { textAlign: "center", padding: 40 } },
                  React.createElement("div", { className: "loading" }, React.createElement("div", { className: "spinner" }))
                ))
              : cases.length === 0
              ? React.createElement("tr", null, React.createElement("td", { colSpan: 12, style: { textAlign: "center", padding: 40, color: "var(--gray-400)" } },
                  "暂无用例，点击「AI 智能生成」或「新增用例」开始"
                ))
              : cases.map(c => React.createElement("tr", { key: c.id, className: selected.has(c.id) ? "selected" : "" },
                  React.createElement("td", null,
                    React.createElement("input", { type: "checkbox", checked: selected.has(c.id), onChange: () => toggleSelect(c.id) })
                  ),
                  React.createElement("td", null, c.id),
                  React.createElement("td", null,
                    React.createElement("a", { href: "#", onClick: e => { e.preventDefault(); setShowDetail(c); }, style: { color: "var(--primary)", textDecoration: "none", fontWeight: 500 } }, c.title)
                  ),
                  React.createElement("td", null, c.module_name),
                  React.createElement("td", null, c.test_type),
                  React.createElement("td", null, React.createElement("span", { className: `badge badge-${c.priority?.toLowerCase()}` }, c.priority)),
                  React.createElement("td", null, React.createElement("span", { className: `badge badge-${c.severity}` }, c.severity)),
                  React.createElement("td", null, React.createElement("span", { className: `badge badge-${c.status}` }, c.status)),
                  React.createElement("td", null, c.tags || "-"),
                  React.createElement("td", null, c.author || "-"),
                  React.createElement("td", null, c.updated_at ? new Date(c.updated_at).toLocaleDateString("zh-CN") : "-"),
                  React.createElement("td", null, React.createElement("div", { className: "actions" },
                    React.createElement("button", { className: "btn btn-outline btn-sm", onClick: () => setShowDetail(c) }, "查看"),
                    React.createElement("button", { className: "btn btn-outline btn-sm", onClick: () => { setEditingCase(c); setShowForm(true); } }, "编辑"),
                    React.createElement("button", { className: "btn btn-danger btn-sm", onClick: () => setShowConfirm({ type: "case", id: c.id, title: c.title }) }, "删除")
                  ))
                ))
          )
        )
      ),
      cases.length > 0 && React.createElement("div", { style: { marginTop: 12, fontSize: 13, color: "var(--gray-500)" } },
        `共 ${cases.length} 条用例，选中 ${selected.size} 条`
      )
    );
  };

  // ============================================================
  // 主渲染
  // ============================================================
  return React.createElement("div", { className: "app" },
    React.createElement("header", { className: "header" },
      React.createElement("h1", null, "\uD83D\uDD0D 测试用例生成与管理平台"),
      React.createElement("div", { className: "header-right" },
        React.createElement("span", null, `test-master v1.0 | 模式: ${aiMode}`)
      )
    ),
    React.createElement("nav", { className: "nav" },
      React.createElement("button", { className: `nav-btn ${tab === "cases" ? "active" : ""}`, onClick: () => setTab("cases") }, "\uD83D\uDCCB 用例列表"),
      React.createElement("button", { className: `nav-btn ${tab === "ai" ? "active" : ""}`, onClick: () => setTab("ai") }, "\u2728 AI 生成"),
      React.createElement("button", { className: `nav-btn ${tab === "modules" ? "active" : ""}`, onClick: () => setTab("modules") }, "\uD83D\uDCC2 模块管理")
    ),
    React.createElement("main", { className: "main" },
      renderStats(),
      tab === "ai" && renderAIPanel(),
      tab === "cases" && renderCases(),
      tab === "modules" && renderModules()
    ),

    // 弹窗
    showForm && React.createElement(CaseForm, {
      initial: editingCase, modules, onSave: handleSave, onClose: () => { setShowForm(false); setEditingCase(null); }
    }),
    showDetail && React.createElement(CaseDetail, { item: showDetail, onClose: () => setShowDetail(null) }),
    showConfirm && React.createElement(ConfirmDialog, {
      title: showConfirm.type === "batch" ? "批量删除" : showConfirm.type === "module" ? "删除模块" : "删除用例",
      message: showConfirm.type === "batch" ? `确认删除选中的 ${selected.size} 条用例？` :
               showConfirm.type === "module" ? `确认删除模块「${showConfirm.name}」及其下所有用例？` :
               `确认删除用例「${showConfirm.title}」？`,
      warn: "此操作不可恢复",
      onConfirm: () => showConfirm.type === "batch" ? handleBatchDelete() :
                         showConfirm.type === "module" ? handleDeleteModule(showConfirm.id) :
                         handleDelete(showConfirm.id),
      onCancel: () => setShowConfirm(null),
    }),
    showLocalFallback && React.createElement(ConfirmDialog, {
      title: showLocalFallback.title,
      message: showLocalFallback.message,
      warn: showLocalFallback.warn,
      onConfirm: showLocalFallback.onConfirm,
      onCancel: showLocalFallback.onCancel,
    }),
    React.createElement(Toast, { toasts })
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(React.createElement(App));
