"""校园垃圾分类智能助手 —— 第二刀：接入工具化 RAG 分类规则检索
在 garbage_step1 基础上加 search_rules：模型遇到"怎么分 / 为什么 / 校园怎么投"时先查规则，
规则原文回填进 messages，回答能引用原文供核对（可溯源判据）。
骨架与电商 shop_step2.py 完全一致。
"""
import math
import uuid

from openai import OpenAI
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent

from garbage_step1 import (
    KEY, BASE_URL, MODEL,
    search_garbage, check_grounding, collect_tool_result, log,
)


def cosine(a, b):
    """余弦相似度：比方向不比长度。内联避免导入副作用。"""
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb)


EMBED_MODEL = "qwen3.7-text-embedding-flash"   # shop_step2 验证过能跑的模型名
emb_client = OpenAI(api_key=KEY, base_url=BASE_URL, timeout=30, max_retries=2)

GARBAGE_GUIDES = [
    "大类判定顺序：先看是否有害——废电池、过期药品、废灯管、油漆等含毒性物质属有害垃圾；再看是否可回收——干净的纸、塑料、玻璃、金属属可回收物；易腐食物残余属厨余垃圾；其余受污染或难降解的属其他垃圾。",
    "投放颜色：蓝色桶投可回收物，红色桶投有害垃圾，绿色桶投厨余垃圾，灰色桶投其他垃圾。",
    "常见误区：用过的纸巾、一次性口罩、破损陶瓷杯、大骨头、榴莲壳因受污染或难降解，不属于可回收物或厨余垃圾，应投其他垃圾；干净的快递纸箱、矿泉水瓶才是可回收物。",
    "校园投放要求：宿舍区设四类垃圾桶，快递纸箱拆平去胶带后投蓝色桶，废电池与过期药品单独投红色桶不得混入其他垃圾，厨余垃圾沥干汤水后投绿色桶。",
]


@tool
def search_rules(question: str) -> str:
    """查校园垃圾分类规则与常见误区。当用户问'怎么分''为什么''哪些算可回收''校园怎么投'这类规则问题时调用。返回规则原文，供回答引用核对。"""
    try:
        texts = [question] + GARBAGE_GUIDES
        resp = emb_client.embeddings.create(model=EMBED_MODEL, input=texts)
        vs = [v.embedding for v in resp.data]
        scored = [(cosine(vs[0], vs[i + 1]), GARBAGE_GUIDES[i]) for i in range(len(GARBAGE_GUIDES))]
        scored.sort(key=lambda x: x[0], reverse=True)
        if scored[0][0] < 0.25:
            return "规则库里没有相关内容。"
        return scored[0][1]
    except Exception as e:
        log.error("规则检索失败: %s", type(e).__name__)
        return "分类规则暂时不可用。"


SYSTEM = """你是校园垃圾分类助手。规则：
1. 只能用工具查分类和规则，禁止凭记忆编造任何垃圾属于哪一类、依据或投放要求。
2. 用户问某样具体垃圾属于哪一类、怎么扔时，用 search_garbage 查。
3. 用户问'怎么分''为什么''有哪些误区''校园怎么投'这类规则问题时，先调用 search_rules 查规则，并引用规则原文。
4. 回答里的分类名称（可回收物/有害垃圾/厨余垃圾/其他垃圾）必须来自工具返回，不许自己编。
5. 工具没查到就说不知道，不要捏造分类。
"""

llm = ChatOpenAI(
    model=MODEL, api_key=KEY, base_url=BASE_URL,
    temperature=0, request_timeout=30, max_retries=2,
)
agent = create_agent(
    model=llm, tools=[search_garbage, search_rules], system_prompt=SYSTEM,
)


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
    ask("用过的一次性口罩为什么不是可回收物，应该怎么扔")
