"""垃圾分类 Web 版零成本自检（不调 LLM，用 TestClient 测路由与校验）"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from fastapi.testclient import TestClient
import garbage_web as w

client = TestClient(w.app)
passed = 0
total = 0


def check(name, cond):
    global passed, total
    total += 1
    passed += bool(cond)
    print(f"{name} {'PASS' if cond else 'FAIL'}")


check("W01 /health 返回 UP", client.get("/health").json()["status"] == "UP")
check("W02 会话隔离 garbage_assistant", client.get("/health").json()["session"] == "garbage_assistant")
r = client.get("/")
check("W03 首页 HTML 含标题", r.status_code == 200 and "校园垃圾分类智能助手" in r.text)
check("W04 空问题拦截 422", client.post("/chat", json={"question": ""}).status_code == 422)
check("W05 超长问题拦截 422", client.post("/chat", json={"question": "x" * 501}).status_code == 422)
check("W06 缺字段拦截 422", client.post("/chat", json={}).status_code == 422)
check("W07 限流常量就位", w.RATE_MAX == 20 and w.CALL_TIMEOUT_SEC == 90)
check("W08 回放用全量不用截断", "load_all_from_mysql" in open(w.__file__, encoding="utf-8").read())

print(f"\n{passed}/{total} 通过")
if passed != total:
    raise SystemExit(1)
