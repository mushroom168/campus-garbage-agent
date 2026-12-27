# 校园垃圾分类智能助手（Agent 练习项目）

一个端到端的 LLM Agent 练习项目，以"校园垃圾分类"为业务场景，独立实现，不依赖任何毕设仓库。
四刀递进：CLI 竖切片 → 工具化 RAG → 外存记忆 → FastAPI Web。

## 技术栈

- Python 3.11（推荐 conda 环境 `agent311`）
- LangChain `create_agent` + `langchain-openai`（DashScope compatible-mode）
- OpenAI 兼容 embeddings（余弦相似度做规则检索）
- MySQL 8.0（全量长期记忆）+ Redis（最近 4 条热缓存）
- FastAPI + Uvicorn（Web 界面）

依赖安装（在 Python 3.11 环境）：

```
pip install langchain langchain-openai openai pymysql redis fastapi uvicorn
```

## 启动

环境变量（凭据只从环境变量读取，不写死在代码里）：

```
set DASHSCOPE_API_KEY=你的key
```

CLI 竖切片（第一刀，单工具 + 分类溯源）：

```
python garbage_step1.py
```

工具化 RAG 规则检索（第二刀）：

```
python garbage_step2.py
```

外存记忆多轮对话（第三刀，需本机 MySQL + Redis 在跑）：

```
python garbage_step3.py
```

Web 版（第四刀，浏览器打开 http://127.0.0.1:8001）：

```
python garbage_web.py
```

零成本自检（不调 LLM、不花额度）：

```
python eval_garbage.py
python eval_garbage_web.py
```

## 目录

| 文件 | 作用 |
|---|---|
| `garbage_data.json` | 9 条校园常见垃圾模拟库（分类 / 依据 / 投放要求） |
| `garbage_step1.py` | 第一刀：决策 → `search_garbage` 工具 → `check_grounding` 分类溯源 |
| `garbage_step2.py` | 第二刀：加 `search_rules`（RAG 规则检索，余弦相似度取 top1） |
| `garbage_step3.py` | 第三刀：MySQL + Redis 外存记忆，多轮追问 |
| `garbage_web.py` | 第四刀：FastAPI Web 包装（限流 / 超时 / 输入校验 / 降级） |
| `memory_store.py` | 记忆层：MySQL 全量 + Redis 热缓存，会话隔离 |
| `eval_garbage.py` / `eval_garbage_web.py` | 纯函数门禁与 Web 路由自检 |

## 关键设计（面试可讲）

1. **分类溯源 `check_grounding`**：回答里出现的类别词（可回收物 / 有害垃圾 / 厨余垃圾 / 其他垃圾）必须能在工具返回里找到，防"分类幻觉"。与电商场景的数字溯源同源，只是对账对象从数字换成类别词。
2. **工具结果全保留**：`collect_tool_result` 用 `+=` 拼接所有 tool 消息，新增工具天然进入来源池，不改校验代码。
3. **外存记忆回放的坑**：Redis 按固定条数截断会把 `AIMessage(tool_calls)` 和对应 `ToolMessage` 拆散，导致重启回放 400。本项目的 Web 版改用 MySQL 全量 `load_all_from_mysql()` 回放，从源头保证 tool 消息配对完整；也可按完整轮次（以 `human` 为起点）截断。
4. **软约束 vs 硬约束**：system prompt 里"不许编分类"是软约束，`check_grounding` 是硬约束；模型偶尔不听，靠程序校验兜底。
