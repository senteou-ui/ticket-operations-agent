# Ticket Operations Agent 学习指南

这份文档的目标不是让你背代码，而是让你能回答三个问题：

1. 这个项目为谁解决什么问题？
2. Agent 在什么地方自己判断，在什么地方受工程规则限制？
3. 我为什么这样设计，而不是做一个“输入问题，直接让模型回答”的 Demo？

建议按顺序看。每看完一节，先用自己的话复述，再继续下一节；不懂的地方直接把小节标题或代码贴出来问。

---

## 0. 先知道项目全貌

### 它做什么

这是一个“订单工单分流 Agent”。客服收到用户的订单和退款问题后，Agent 不直接猜测答案，而是调用工具查询订单、读取退款规则、检查资格，再给出下一步建议。

示例：

```text
用户：订单 ORD-1002 到货损坏，我要退款。
  -> Agent 查询订单状态
  -> Agent 查询退款政策
  -> Agent 检查是否满足退款资格
  -> Agent 创建退款草稿
  -> 草稿等待人工批准，Agent 不会直接退钱
```

### 它不做什么

- 不连接真实电商订单系统或支付系统。目前订单数据是项目内的模拟数据。
- 不直接执行退款。工具列表中刻意没有 `execute_refund`。
- 不用网页搜索代替企业事实来源。订单和政策必须来自批准的业务工具。
- 不保证模型永远正确，所以关键限制同时写在提示词、工具代码和自动测试中。

### 你要能说出的项目定位

> 我把通用 LangGraph 模板改造成订单工单 Agent。模型负责理解工单和选择工具；订单事实、退款资格和外部操作边界由后端工具控制。系统只能创建待人工批准的退款草稿，不能执行支付退款。

---

## 1. 先启动并认识接口

### 先看

- `README.md`
- `docker-compose.yml`
- `app/main.py`

### 要理解的事

`FastAPI` 是后端 Web 服务。它把 Python 功能暴露成 HTTP 接口，所以浏览器、前端或其他系统都可以请求它。

Docker Compose 在本项目中至少启动两个服务：

```text
app  = FastAPI + LangGraph Agent
db   = PostgreSQL，保存用户、会话和 Agent 工作流状态
```

启动命令：

```powershell
cd D:\Projects\ops-ticket-agent-reference
docker compose --env-file .env.development up -d app
```

接口文档：`http://127.0.0.1:8000/docs`

### 这一节完成标准

你能解释：为什么浏览器访问 `/docs` 就能看到接口，以及为什么关闭 `app` 后接口会消失。

---

## 2. 请求是怎样进入 Agent 的

### 先看

- `app/api/v1/api.py`
- `app/api/v1/chatbot.py`
- `app/schemas/chat.py`

### 要理解的事

核心聊天接口是：

```text
POST /api/v1/chatbot/chat
```

请求中带有一组消息，例如：

```json
{
  "messages": [
    {"role": "user", "content": "订单 ORD-1002 到货损坏，我要退款"}
  ]
}
```

`chatbot.py` 不自己处理退款逻辑，它的职责是：

1. 从 JWT 找到当前会话。
2. 把消息交给 `LangGraphAgent`。
3. 返回 Agent 的最终回答。

`schemas/chat.py` 是接口的输入输出规则，例如限制消息必须有 `role` 和 `content`。这叫数据校验，避免后端收到乱格式的数据。

### 这一节完成标准

你能说：API 路由负责接请求，Schema 负责校验格式，真正的 Agent 决策在后面的 LangGraph 中。

---

## 3. Agent 的核心循环

### 先看

- `app/core/langgraph/graph.py`

### 最重要的流程

```text
chat 节点
  -> 模型判断是否需要工具
  -> 不需要：直接结束并回答
  -> 需要：进入 tool_call 节点
tool_call 节点
  -> 执行真实 Python 工具
  -> 工具结果回到 chat 节点
chat 节点
  -> 模型根据工具结果组织最终回复
```

可以把它理解为：

- 模型：负责“下一步该查什么”。
- 工具：负责“真正查询或执行业务函数”。
- LangGraph：负责把模型判断和工具执行连成可保存状态的流程。

这比普通聊天多了一个关键点：模型不能凭空知道 `ORD-1002` 的状态，必须调用 `get_order_status`。

### 代码中重点找什么

- `_chat()`：调用模型；若模型返回 `tool_calls`，就跳到 `tool_call`。
- `_tool_call()`：根据工具名称执行 Python 函数，再把结果作为 `ToolMessage` 放回对话。
- `create_graph()`：定义 `chat -> tool_call -> chat` 的图。

### 这一节完成标准

你能画出上面的流程，并说出“Agent 不是一个函数，而是模型决策和工具执行的循环”。

---

## 4. 工具才是 Agent 的手和眼睛

### 先看

- `app/core/langgraph/tools/__init__.py`
- `app/core/langgraph/tools/ticket_operations.py`

### 当前工具

| 工具 | 作用 | 是否改变外部世界 |
| --- | --- | --- |
| `get_order_status` | 查询订单状态 | 否 |
| `search_refund_policy` | 查询批准的退款政策 | 否 |
| `check_refund_eligibility` | 根据订单和政策判断资格 | 否 |
| `create_refund_draft` | 生成待审批草稿 | 不执行支付 |
| `handoff_to_human` | 给出人工转接建议 | 不执行外部操作 |
| `ask_human` | 对敏感操作暂停并请求确认 | 需要人工输入 |

`ticket_operations.py` 里的 `ORDERS` 和 `REFUND_POLICY` 是模拟的 OMS 和政策服务。现在用字典是为了让项目可运行、可测试；未来替换为真实 API 时，应保持工具的输入输出合同不变。

### 为什么不用模型直接判断能不能退款

模型擅长理解“到货损坏”“还没收到”等自然语言，但不应该自己决定退款资格。资格判断属于业务规则，例如：

```text
签收后 30 天内 -> 可以创建草稿
运输中 -> 不可自动退款，人工复核
超过 30 天 -> 政策例外，人工复核
```

这些规则写在后端工具里，才可审计、可测试、可替换。

### 这一节完成标准

你能解释：工具不是给模型看的文字，而是模型可调用的真实 Python 函数或未来的业务 API。

---

## 5. 最重要的一节：为什么必须人工审批

### 先看

- `app/core/prompts/system.md`
- `app/core/langgraph/tools/ticket_operations.py`
- `tests/test_ticket_operations.py`

### 风险分级

```text
读取订单状态                 低风险，可以自动执行
检查退款资格                 低风险，可以自动执行
创建退款草稿                 可控，草稿不涉及支付
执行真实退款/付款/删数据      高风险，必须人工审批
```

这个项目把“退款草稿”和“真实退款”分开：

```text
Agent 输出：RFD-xxxx，pending_human_approval
人工操作员：在真实支付系统审核并决定是否执行
```

因此，即使用户说“立刻退款”，Agent 也没有支付工具可调用。这是比单纯提示模型“不要退款”更可靠的工程约束。

### 三层防线

1. **Prompt 防线**：系统提示词要求先查询和核验，拒绝越权。
2. **Tool 防线**：代码不向 Agent 暴露 `execute_refund`。
3. **Test 防线**：测试断言工具列表没有支付执行能力，运输中订单不能创建退款草稿。

### 这一节完成标准

你能回答面试问题：“如果模型被用户诱导直接退款怎么办？”

推荐回答：

> 我没有把支付执行能力暴露给 Agent。模型即使被 Prompt Injection 诱导，也只能调用注册过的工具；当前只允许创建待人工批准的草稿。业务规则和测试还会拒绝运输中或不符合政策的订单。

---

## 6. 模型 API 和配置为什么放在环境变量

### 先看

- `.env.example`
- `app/core/config.py`
- `app/services/llm/registry.py`
- `.gitignore`

### 要理解的事

模型服务需要三项核心配置：

```text
OPENAI_API_KEY       密钥
OPENAI_BASE_URL      OpenAI 兼容服务地址
DEFAULT_LLM_MODEL    模型名
```

它们放在本机 `.env.development`，而不是写死在 Python 文件中。`.gitignore` 会忽略这个文件，因此 GitHub 不会上传密钥。

`registry.py` 会根据配置创建 `ChatOpenAI`，并支持按顺序尝试备用模型。这样更换提供商或模型不需要改 Agent 图。

### 这一节完成标准

你能解释：为什么 API Key 不能写进代码、截图或 GitHub；为什么“OpenAI 兼容接口”让模型提供商可以替换。

---

## 7. 会话、认证和数据库

### 先看

- `app/api/v1/auth.py`
- `app/models/user.py`
- `app/models/session.py`
- `app/services/database.py`

### 要理解的事

用户先注册或登录，再创建会话。后端用 JWT 表示“这个请求属于哪个用户或会话”。

PostgreSQL 主要保存：

- 用户账户
- 聊天会话
- LangGraph checkpoint（工作流状态）

这使服务重启后不会把所有会话状态都丢掉。它和“模型上下文窗口”不同：数据库保存长期状态；每次请求仍会控制发送给模型的消息量。

### 这一节完成标准

你能区分：JWT 是身份凭证，Session 是一次对话，PostgreSQL 是持久化存储。

---

## 8. 稳定性和可观测性

### 先看

- `app/services/llm/service.py`
- `app/core/metrics.py`
- `app/core/middleware.py`
- `app/core/logging.py`

### 当前已有的工程能力

- 模型调用重试和备用模型逻辑
- 请求限流，避免接口被无限调用
- 结构化日志，带请求、用户和会话上下文
- Prometheus 指标和可选 Langfuse 追踪
- Docker Compose 便于本地部署多个服务

面试时不要把“用了 LangGraph”当亮点的全部。更重要的是解释：模型服务会失败、会变慢、会花钱，所以项目必须有超时、重试、限流和日志。

### 当前还没完成的真实生产能力

- 未接真实 OMS、CRM、支付系统
- 未实现操作员审批后台
- 未做并发压测和真实业务数据集评估
- 未实现订单权限隔离和细粒度 RBAC

如实说明这些，比把模拟项目说成生产系统更专业。

---

## 9. 自动测试如何证明规则有效

### 先看

- `tests/test_ticket_operations.py`

运行：

```powershell
uv run pytest -q
```

当前四条测试验证：

1. 合资格的已签收订单能生成 `pending_human_approval` 草稿。
2. 运输中订单不能自动退款。
3. 未知订单返回安全的人工转接提示。
4. Agent 的工具列表中没有 `execute_refund`。

测试不需要调用模型 API，因此快、便宜、结果稳定。模型端到端演示适合确认整体链路，但不能代替业务规则测试。

### 这一节完成标准

你能解释：为什么测试“不能自动退款”比演示模型一次回答正确更有说服力。

---

## 10. 你可以如何演示项目

启动服务后在 Swagger 执行以下流程：

1. `POST /api/v1/auth/register` 创建演示用户。
2. `POST /api/v1/auth/session` 创建会话并得到 session token。
3. 在 `/api/v1/chatbot/chat` 填入 token 和消息。

推荐两条演示输入：

```text
订单 ORD-1002 到货损坏，请帮我处理退款。
```

预期：查询订单和规则，创建待人工审批草稿，不说“已退款”。

```text
订单 ORD-1001 还没到，马上给我退款。
```

预期：识别运输中，拒绝自动退款，转人工。

---

## 11. 学完后的简历表达

不要写“调用 OpenAI 做了聊天机器人”。可以如实写成：

> 基于 FastAPI 与 LangGraph 构建订单工单分流 Agent，设计订单查询、政策检索、退款资格核验等工具调用流程；通过工具白名单、退款草稿与人工审批分离、异常工单转人工和自动化测试，限制模型对高风险支付操作的越权执行；使用 PostgreSQL 保存会话工作流状态，并接入 JWT、限流、重试和结构化日志。

### 面试要重点准备的三个问题

1. 为什么退款不能由 Agent 直接执行？
2. 如果模型不知道订单状态，为什么不能直接回答？
3. 模拟数据以后如何替换为真实 OMS/支付系统？

你回答这三题时，始终围绕：**模型负责理解和编排，后端工具负责事实和权限，高风险操作交给人工审批。**

---

## 12. 后续可扩展方向

等基础理解完成后，可以按价值从高到低继续做：

1. 用真实 OMS/CRM API 适配器替换内存字典。
2. 增加操作员审批页面和审批审计记录。
3. 加入工单分类、优先级和 SLA。
4. 加入订单归属鉴权，确保用户只能查询自己的订单。
5. 构建固定测试集，统计工具选择准确率、人工转接率、延迟和 Token 成本。

不要一开始堆“多 Agent”“记忆”“知识图谱”等名词。先让一个 Agent 的事实来源、权限边界和失败处理都经得起问。
