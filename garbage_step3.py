"""校园垃圾分类智能助手 —— 第三刀：接外存记忆（MySQL 全量 + Redis 近 4 条）
在 garbage_step2 基础上支持多轮追问、退出重开后历史不丢。
会话隔离：SESSION = "garbage_assistant"，与电商 shop_assistant / SQL demo 分开。
"""
import uuid

import memory_store

memory_store.SESSION = "garbage_assistant"
from memory_store import init_db, save_all, load_all_from_mysql
from langchain_core.messages import HumanMessage
from garbage_step2 import agent, check_grounding, collect_tool_result, log


def ask(question: str) -> None:
    trace_id = uuid.uuid4().hex[:8]
    log.info("[%s] 用户问题: %s", trace_id, question)

    history = load_all_from_mysql()

    history = history + [HumanMessage(content=question)]

    try:
        result = agent.invoke({"messages": history})
    except Exception as e:
        log.error("[%s] 调用失败: %s", trace_id, type(e).__name__)
        print("我无法查询分类数据，请稍后再试。")
        return

    new_messages = result["messages"]
    save_all(new_messages)

    tool_result = collect_tool_result(new_messages)
    final = new_messages[-1].content
    log.info("[%s] 工具返回: %s", trace_id, tool_result)
    log.info("[%s] 模型回答: %s", trace_id, final)

    alarms = check_grounding(tool_result, final)
    if alarms:
        log.warning("[%s] 分类溯源报警: %s", trace_id, alarms)
    print("\n助手回答:", final)
    print("原始依据:\n" + (tool_result or "（工具未返回数据）"))
    print("分类溯源:", "报警 " + str(alarms) if alarms else "通过")


if __name__ == "__main__":
    init_db()
    print("会话: garbage_assistant | 输入 quit 退出，重开后历史仍在")
    while True:
        q = input("\n你: ").strip()
        if not q:
            continue
        if q.lower() in ("quit", "exit", "q"):
            break
        ask(q)
