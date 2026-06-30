# -*- coding: utf-8 -*-
"""测试 AI 生成接口"""
import sys
import json
import urllib.request
sys.stdout.reconfigure(encoding='utf-8')

# 先测试 DeepSeek 是否能连通
print("=" * 50)
print("1. 测试 DeepSeek API 直连...")
payload = json.dumps({
    "model": "deepseek-chat",
    "messages": [
        {"role": "user", "content": "Say 'hello' in JSON: {\"reply\":\"hello\"}"}
    ],
    "max_tokens": 50
}).encode('utf-8')

req = urllib.request.Request(
    "https://api.deepseek.com/chat/completions",
    data=payload,
    headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer YOUR_DEEPSEEK_API_KEY",
    }
)
try:
    resp = urllib.request.urlopen(req, timeout=30)
    data = json.loads(resp.read().decode('utf-8'))
    content = data["choices"][0]["message"]["content"]
    print(f"DeepSeek 返回: {content[:200]}")
except Exception as e:
    print(f"DeepSeek 连接失败: {e}")
    sys.exit(1)

print()
print("=" * 50)
print("2. 测试 AI 生成接口...")
prd = """任务模板配置功能：IT Infra角色可进行任务模板的增删改查。
列表页查询项：模板id(精准)、模板名称(模糊)、任务类型(枚举全部)、状态(全部/停用/启用)、操作人(模糊)。
列表字段：模板id、模板名称、任务类型、状态、更新时间、操作人。
新增表单：模板名称(必填，30字符)、形式(必填，枚举"任务"/"公告通知")、触发人(必填，枚举"业务"/"系统")、类型(必填，根据形式联动)、部门(必填)、状态(必填，默认停用)。
删除规则：启用状态不可删，停用状态可删需二次确认。"""

gen_payload = json.dumps({
    "project_name": "任务模板配置-测试",
    "project_description": "任务模板配置功能验证",
    "prd_context": prd,
    "test_types": ["functional"],
    "use_local_engine": False
}).encode('utf-8')

req2 = urllib.request.Request(
    "http://localhost:8000/api/ai/generate",
    data=gen_payload,
    headers={"Content-Type": "application/json"}
)

try:
    resp2 = urllib.request.urlopen(req2, timeout=180)
    result = json.loads(resp2.read().decode('utf-8'))
    points = result.get("points", [])
    cases = result.get("cases", [])
    print(f"成功！测试点: {len(points)}, 测试用例: {len(cases)}")
    if cases:
        for c in cases[:5]:
            print(f"  - [{c.get('priority','?')}] {c.get('title','')}")
    else:
        print("警告：没有生成用例！")
except urllib.error.HTTPError as e:
    body = e.read().decode('utf-8')
    print(f"HTTP {e.code}: {body[:500]}")
except Exception as e:
    print(f"错误: {e}")
