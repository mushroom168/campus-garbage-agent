"""校园垃圾分类智能助手 —— 最后一刀：FastAPI Web 包装
把已盖章的 CLI 核心（garbage_step2 的 agent + memory_store 外存记忆）包成 HTTP 服务：
  GET  /        浏览器聊天页面
  POST /chat    提问，返回回答 + 原始依据 + 分类溯源 + trace_id
  GET  /health  健康检查
与 shop_web.py 同构，两处关键适配：
  1. 回放历史改用 load_all_from_mysql() 全量，避免 Redis 按单条截断拆散 tool 消息的 400 坑；
  2. 溯源校验用 check_grounding（分类词），不是 check_numbers（数字）。
"""
import asyncio
import time
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
import uvicorn

from langchain_core.messages import HumanMessage

import memory_store

memory_store.SESSION = "garbage_assistant"   # 与 garbage_step3 同一会话，隔离电商/SQL 项目
from memory_store import init_db, save_all, load_all_from_mysql
from garbage_step2 import agent, check_grounding, collect_tool_result, log

app = FastAPI(title="校园垃圾分类智能助手")

# 输入校验上限与简易限流（教学版用内存；生产版应换成 Redis 分布式限流 + 多实例共享）
MAX_QUESTION_LEN = 500
RATE_WINDOW_SEC = 60
RATE_MAX = 20
REQUEST_TS: list[float] = []
CALL_TIMEOUT_SEC = 90


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_LEN)


def _run_agent(question: str, trace_id: str) -> dict:
    """同步核心：读记忆 -> 调 Agent -> 存记忆 -> 分类溯源。供线程调用。"""
    history = load_all_from_mysql()   # 全量回放，保证 tool 消息配对完整（不踩 400 坑）
    history = history + [HumanMessage(content=question)]

    result = agent.invoke({"messages": history})
    new_messages = result["messages"]
    save_all(new_messages)

    tool_result = collect_tool_result(new_messages)
    final = new_messages[-1].content
    log.info("[%s] 工具返回: %s", trace_id, tool_result)
    log.info("[%s] 模型回答: %s", trace_id, final)
    alarms = check_grounding(tool_result, final)
    if alarms:
        log.warning("[%s] 分类溯源报警: %s", trace_id, alarms)
    return {
        "answer": final,
        "source": tool_result or "（工具未返回数据）",
        "alarms": alarms,
        "trace_id": trace_id,
        "grounded": len(alarms) == 0,
    }


@app.on_event("startup")
def on_startup():
    init_db()


@app.get("/health")
def health():
    return {"status": "UP", "session": memory_store.SESSION}


@app.post("/chat")
async def chat(req: ChatRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")

    now = time.time()
    REQUEST_TS[:] = [t for t in REQUEST_TS if now - t < RATE_WINDOW_SEC]
    if len(REQUEST_TS) >= RATE_MAX:
        raise HTTPException(status_code=429, detail="请求太频繁，请稍后再试")
    REQUEST_TS.append(now)

    trace_id = uuid.uuid4().hex[:8]
    log.info("[%s] 用户问题: %s", trace_id, question)
    try:
        # 同步 agent.invoke 丢进线程池，避免阻塞事件循环；再套 wall-clock 超时
        data = await asyncio.wait_for(
            asyncio.to_thread(_run_agent, question, trace_id),
            timeout=CALL_TIMEOUT_SEC,
        )
        return data
    except asyncio.TimeoutError:
        log.error("[%s] 调用超时", trace_id)
        return {"answer": "查询超时，请稍后再试。", "trace_id": trace_id, "grounded": False}
    except Exception as e:
        log.error("[%s] 调用失败: %s", trace_id, type(e).__name__)
        return {"answer": "我无法查询分类数据，请稍后再试。", "trace_id": trace_id, "grounded": False}


PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>校园垃圾分类智能助手</title>
<style>
  body { font-family: sans-serif; max-width: 720px; margin: 40px auto; padding: 0 16px; color: #222; }
  h1 { font-size: 20px; }
  #log { border: 1px solid #ddd; border-radius: 8px; padding: 12px; height: 420px; overflow-y: auto; }
  .q { margin: 10px 0 4px; font-weight: 600; }
  .a { margin: 0 0 6px; white-space: pre-wrap; line-height: 1.6; }
  .meta { font-size: 12px; color: #666; border-top: 1px dashed #eee; padding-top: 4px; margin-bottom: 12px; }
  .row { display: flex; gap: 8px; margin-top: 12px; }
  input { flex: 1; padding: 10px; border: 1px solid #ccc; border-radius: 6px; font-size: 14px; }
  button { padding: 10px 20px; border: none; border-radius: 6px; background: #0F6E56; color: #fff; cursor: pointer; }
  .warn { color: #A32D2D; }
</style>
</head>
<body>
<h1>校园垃圾分类智能助手</h1>
<div id="log"></div>
<div class="row">
  <input id="q" placeholder="例如：废电池属于什么垃圾，应该怎么扔" />
  <button id="send">发送</button>
</div>
<script>
const log = document.getElementById('log');
const q = document.getElementById('q');
function add(cls, text) {
  const d = document.createElement('div');
  d.className = cls;
  d.textContent = text;
  log.appendChild(d);
  log.scrollTop = log.scrollHeight;
}
async function send() {
  const text = q.value.trim();
  if (!text) return;
  add('q', '你：' + text);
  q.value = '';
  add('a', '思考中…');
  try {
    const r = await fetch('/chat', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: text})
    });
    const data = await r.json();
    const nodes = log.querySelectorAll('.a');
    nodes[nodes.length - 1].textContent = data.answer;
    const flag = data.grounded ? '分类溯源通过' : '分类溯源报警：' + (data.alarms || []).join(',');
    add('meta', 'trace=' + data.trace_id + ' | ' + flag + '\\n依据：' + (data.source || ''));
    if (!data.grounded) nodes[nodes.length - 1].classList.add('warn');
  } catch (e) {
    add('a', '请求失败：' + e);
  }
}
document.getElementById('send').onclick = send;
q.addEventListener('keydown', e => { if (e.key === 'Enter') send(); });
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
