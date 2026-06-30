# test_extract_fix.py - 测试修复后的 _extract_json
import sys, json
sys.stdout.reconfigure(encoding='utf-8')
from ai_service import _extract_json

tests = [
    # 标准 markdown 代码块
    ('```json\n{"a": 1}\n```', True),
    # 尾随逗号
    ('{"a": 1,}', True),
    # 数组尾随逗号
    ('[1, 2,]', True),
    # 复杂嵌套尾随逗号
    ('{"a": [1, 2,], "b": {"c": 3,}}', True),
    # 正常 JSON
    ('{"a": 1}', True),
    # 非 JSON
    ('hello world', False),
    # markdown + 尾随逗号
    ('```json\n{"a": 1,}\n```', True),
    # 末尾空白 + ```
    ('```json\n{"a": 1}\n```  ', True),
]

for text, should_pass in tests:
    result = _extract_json(text)
    status = "OK" if (result is not None) == should_pass else "FAIL"
    print(f"[{status}] {repr(text[:50])}... => {type(result).__name__ if result else 'None'}")
