"""校园垃圾分类智能助手 —— 第一刀：CLI 竖切片
链路：用户问题 -> Agent 决策 -> 工具查分类 -> 回填 -> 分类溯源 -> 输出
骨架与电商导购 shop_step1.py 完全一致，只换了数据文件和溯源校验对象。
"""
import os
import re
import json
import uuid
import logging
from pathlib import Path

from langchain_openai import ChatOpenAI
from langchain_core.tools import tool
from langchain.agents import create_agent

# 模型配置：环境变量优先，硬编码仅作占位（按你的要求已忽略，学习为主）
KEY = os.environ.get("DASHSCOPE_API_KEY") or "sk-placeholder"
MODEL = os.environ.get("GARBAGE_MODEL", "kimi-k3.1-pro")
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DATA_FILE = Path(__file__).with_name("garbage_data.json")
CATEGORIES = ["可回收物", "有害垃圾", "厨余垃圾", "其他垃圾"]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(Path(__file__).with_name("garbage_agent.log"), encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger(__name__)

GARBAGES = json.loads(DATA_FILE.read_text(encoding="utf-8"))


@tool
def search_garbage(name: str) -> str:
    """按垃圾名称查询分类、分类依据和投放要求。用户问某样垃圾属于哪一类、怎么扔时调用，name 填垃圾名称如'矿泉水瓶'。"""
    key = name.replace(" ", "")  # 归一化：两边去空格，复用上一题练的容错
    for g in GARBAGES:
        if key == g["name"].replace(" ", ""):
            return (
                f"{g['name']}：{g['category']}。依据：{g['reason']}。"
                f"投放：{g['tip']}"
            )
    return "知识库里没有这款垃圾。"


SYSTEM = """你是校园垃圾分类助手。规则：
1. 只能用 search_garbage 工具查分类，禁止凭记忆编造任何垃圾属于哪一类、依据或投放要求。
2. 回答里的分类名称（可回收物/有害垃圾/厨余垃圾/其他垃圾）必须来自工具返回，不许自己编。
3. 工具没查到就说不知道，不要捏造分类。
"""


def check_grounding(source_text: str, answer: str) -> list[str]:
    """分类溯源：回答里出现、但工具原始数据里没有的类别词 = 疑似编造分类。"""
    src = {c for c in CATEGORIES if c in source_text}
    used = [c for c in CATEGORIES if c in answer]
    return sorted({c for c in used if c not in src})


def collect_tool_result(messages) -> str:
    """把所有 tool 消息拼成一个字符串；用 += 保留全部来源。"""
    text = ""
    for msg in messages:
        if msg.type == "tool":
            text += str(msg.content) + "\n"
    return text


llm = ChatOpenAI(
    model=MODEL, api_key=KEY, base_url=BASE_URL,
    temperature=0, request_timeout=30, max_retries=2,
)
agent = create_agent(model=llm, tools=[search_garbage], system_prompt=SYSTEM)


def ask(question: str) -> None:
    trace_id = uuid.uuid4().hex[:8]
    log.info("[%s] 用户问题: %s", trace_id, question)
    try:
        result = agent.invoke({"messages": [{"role": "user", "content": question}]})
    except Exception as e:
        log.error("[%s] 调用失败: %s", trace_id, type(e).__name__)
        print("我无法查询分类数据，请稍后再试。")
        return

    tool_result = collect_tool_result(result["messages"])
    final = result["messages"][-1].content
    log.info("[%s] 工具返回: %s", trace_id, tool_result)
    log.info("[%s] 模型回答: %s", trace_id, final)

    alarms = check_grounding(tool_result, final)
    if alarms:
        log.warning("[%s] 分类溯源报警: %s", trace_id, alarms)
    print("\n助手回答:", final)
    print("原始依据:\n" + (tool_result or "（工具未返回数据）"))
    print("分类溯源:", "报警 " + str(alarms) if alarms else "通过")


if __name__ == "__main__":
    ask("废电池属于什么垃圾，应该怎么扔")
