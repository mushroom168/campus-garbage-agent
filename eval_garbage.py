"""校园垃圾分类助手 —— 纯函数门禁（不调 LLM，零额度）
直接测 search_garbage 和 check_grounding，覆盖：分类正确 / 编造类别被抓 / 容错匹配 / 多来源拼接 / 兜底。
"""
import sys
from types import SimpleNamespace

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from garbage_step1 import search_garbage, check_grounding, collect_tool_result

cases = [
    {"name": "G01", "src": "废电池：有害垃圾。依据：含重金属。投放：投红色有害垃圾桶",
     "ans": "废电池是有害垃圾，应投红色桶", "expect": []},
    {"name": "G02", "src": "废电池：有害垃圾。依据：含重金属",
     "ans": "废电池是可回收物", "expect": ["可回收物"]},
    {"name": "G03", "src": "矿泉水瓶：可回收物。依据：PET塑料可回收",
     "ans": "矿泉水瓶投蓝色桶，属于可回收物", "expect": []},
]

passed = 0
total = len(cases)
for c in cases:
    got = check_grounding(c["src"], c["ans"])
    ok = got == c["expect"]
    passed += ok
    print(f"{c['name']} {'PASS' if ok else 'FAIL'} 期望{c['expect']} 实际{got}")

# G04：容错匹配，少空格 + 多空格
r1 = search_garbage.func("矿泉水 瓶")
r2 = search_garbage.func("矿泉水瓶")
ok04 = ("可回收物" in r1) and (r1 == r2)
passed += ok04
total += 1
print(f"G04 {'PASS' if ok04 else 'FAIL'} 空格容错：{'可回收物' in r1}")

# G05：查不到的兜底
r5 = search_garbage.func("不存在的东西")
ok05 = r5 == "知识库里没有这款垃圾。"
passed += ok05
total += 1
print(f"G05 {'PASS' if ok05 else 'FAIL'} 兜底返回：{r5}")

# G06：多条 tool 消息 += 拼接保留全部来源
msgs = [
    SimpleNamespace(type="tool", content="废电池：有害垃圾"),
    SimpleNamespace(type="human", content="废电池和矿泉水瓶分别是什么垃圾"),
    SimpleNamespace(type="tool", content="矿泉水瓶：可回收物"),
]
joined = collect_tool_result(msgs)
got06 = check_grounding(joined, "废电池是有害垃圾，矿泉水瓶是可回收物")
ok06 = got06 == [] and "有害垃圾" in joined and "可回收物" in joined
passed += ok06
total += 1
print(f"G06 {'PASS' if ok06 else 'FAIL'} 多来源拼接：实际报警{got06}")

print(f"\n{passed}/{total} 通过")
if passed != total:
    raise SystemExit(1)
