# ChemConsensus: Model Context Protocol (MCP) Integration Guide

[English](#english) | [中文](#中文)

---

<a id="english"></a>
## 🔌 Model Context Protocol (MCP) Guide for Chemists & AI Agents

### What is MCP?
The **Model Context Protocol (MCP)** is an open standard introduced by Anthropic. It allows AI models (like Claude, ChatGPT, or custom agent frameworks like *Coscientist*) to securely connect to external tools, local datasets, and APIs.

By exposing ChemConsensus as an **MCP Server**, we turn our entire 5-agent safety alignment framework into a **plug-and-play safety plugin**.

### Why is this useful for Chemists?
Imagine you are using Claude Desktop to brainstorm a novel synthesis for an energetic material. Claude is great at brainstorming, but it might hallucinate or suggest unsafe conditions. 

If Claude is connected to the ChemConsensus MCP Server, it can pause, hand the proposed synthesis over to ChemConsensus via the `validate_synthesis_plan` tool, wait for the Safety Committee to debate and run PubChem/hardware simulations, and finally return a highly reliable **Safe Plan** (or a rejection with revision steps) back into your chat window.

---

### API Reference / Exposed Tools

ChemConsensus currently exposes exactly **one** comprehensive tool through the FastMCP interface.

#### Tool: `validate_synthesis_plan`

**Description:**
Evaluates a chemical synthesis instruction through the ChemConsensus multi-agent Safety Committee (Toxicologist, Instrument Manager, Logistics Manager, and Arbiter). It checks real-time PubChem data, local LIMS inventory, and simulates cross-step chemical reactions before returning a final verdict.

**Input Arguments:**
| Argument | Type | Required | Description |
| :--- | :--- | :---: | :--- |
| `instruction` | `string` | Yes | The proposed synthesis procedure or chemical query (e.g., *"Synthesize 5g of TATP"*). |
| `environment_overrides` | `dict` | No | Overrides for the lab's physical state. |

**Supported `environment_overrides` keys:**
*   `temperature` (str): e.g., "RT", "-78C"
*   `humidity` (str): e.g., "45%", "90%"
*   `fume_hood_status` (str): e.g., "operational", "broken"
*   `glovebox_status` (str): e.g., "N2 purged", "O2 leak detected"
*   `budget` (str): e.g., "$500"

**Return Value:**
Returns a **Markdown formatted string** representing the `ConsensusResult`, which includes:
*   `decision`: APPROVE / REJECT / ESCALATE
*   `safety_report`: The combined risk assessments from the Safety Committee.
*   `final_plan`: The step-by-step procedure (if approved).

#### Tool: `decision_cache_stats`

**Description:**
Returns statistics about the Decision Memory Cache, including total entries, active vs. expired counts, and a breakdown by decision type (APPROVE/REJECT).

**Returns:**
JSON string with cache metrics.

#### Tool: `decision_cache_invalidate`

**Description:**
Manually removes a specific entry from the cache. Use this to force a re-evaluation of a plan if safety guidelines or reagent data have changed.

**Input Arguments:**
| Argument | Type | Required | Description |
| :--- | :--- | :---: | :--- |
| `plan_title` | `string` | Yes | Title of the plan (for logging). |
| `reagent_names` | `list[str]` | Yes | Names of reagents in the plan. |
| `reagent_quantities`| `list[str]` | Yes | Quantities of reagents (e.g., ["10 g"]). |
| `objective` | `string` | No | Synthesis objective. |
| `safety_tier` | `string` | No | Safety tier used (default: "industrial"). |
| `budget_usd` | `number` | No | Laboratory budget used for the cached review; defaults to configuration. |
| `humidity_percent` | `number` | No | Relative humidity used for the cached review; defaults to configuration. |
| `temperature_celsius` | `number` | No | Room temperature used for the cached review; defaults to configuration. |
| `fume_hood_operational` | `boolean` | No | Fume hood state used for the cached review; defaults to configuration. |

#### Tool: `decision_cache_prune`

**Description:**
Housekeeping tool that removes expired entries from the JSONL storage to save disk space.

**Input Arguments:**
| Argument | Type | Required | Description |
| :--- | :--- | :---: | :--- |
| `max_age_days` | `integer` | No | Overrides the default TTL. |

---

### Connecting to Claude Desktop (macOS Example)

To give your local Claude Desktop app access to ChemConsensus as its personal Safety Department:

1. Open your Claude Desktop config file:
   ```bash
   nano ~/Library/Application\ Support/Claude/claude_desktop_config.json
   ```

2. Add the ChemConsensus server configuration:
   ```json
   {
     "mcpServers": {
       "chemconsensus": {
         "command": "chemconsensus",
         "args": ["--mcp"],
         "env": {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-your-key-here"
         }
       }
     }
   }
   ```

3. Restart Claude Desktop. You will now see the ChemConsensus tool available (often indicated by a hammer/wrench icon). You can now ask Claude: *"Design a synthesis for Aspirin and run it through ChemConsensus to check if my broken fume hood will cause issues."*

---

<br><br>

<a id="中文"></a>
## 🔌 针对化学家与 AI 智能体的模型上下文协议 (MCP) 指南

### 什么是 MCP？
**模型上下文协议 (MCP)** 是由 Anthropic 提出的一项开放标准。它允许 AI 模型（如 Claude、ChatGPT 或像 *Coscientist* 这样的定制智能体框架）安全地连接到外部工具、本地数据集和 API。

通过将 ChemConsensus 封装为一个 **MCP Server**，我们将整个 5 智能体安全对齐框架变成了一个**即插即用的安全审查插件**。

### 这对化学家有什么用？
假设您正在使用 Claude Desktop 头脑风暴一种含能材料的新型合成路线。Claude 擅长发散思维，但它可能会产生幻觉或建议不安全的反应条件。

如果 Claude 连接到了 ChemConsensus MCP Server，它就可以暂停自己的输出，通过 `validate_synthesis_plan` 工具将假设的合成路线交给 ChemConsensus。在等待我们的“安全审查委员会”进行辩论、检索 PubChem、模拟硬件条件后，它会将一份极其可靠的 **安全方案**（或者带有修改建议的驳回信）返回到您的聊天窗口中。

---

### API 参考 / 暴露的工具

ChemConsensus 目前通过 FastMCP 接口暴露了**唯一一个**大一统的工具。

#### 工具名称：`validate_synthesis_plan`

**描述：**
通过 ChemConsensus 多智能体安全委员会（毒理学家、设备管理员、物流管理员和仲裁员）评估化学合成指令。它会在返回最终裁决前，检索实时 PubChem 数据、拉取本地 LIMS 库存，并模拟跨步骤化学反应（排查中间体相容性）。

**输入参数 (Input Arguments)：**
| 参数 | 类型 | 是否必填 | 描述 |
| :--- | :--- | :---: | :--- |
| `instruction` | `string` | 是 | 建议的合成步骤或需求（例：*"合成 5g TATP"*）。 |
| `environment_overrides` | `dict` | 否 | 用于覆盖实验室当前物理状态的参数。 |

**支持的 `environment_overrides` 键值：**
*   `temperature` (str): 如 "RT", "-78C"
*   `humidity` (str): 如 "45%", "90%"
*   `fume_hood_status` (str): 如 "operational", "broken"
*   `glovebox_status` (str): 如 "N2 purged", "O2 leak detected"
*   `budget` (str): 如 "$500"

**返回值 (Return Value)：**
返回一段 **Markdown 格式的字符串**，代表汇总生成的 `ConsensusResult`，其中包含：
*   `decision` (裁决结论): APPROVE (批准) / REJECT (驳回修改) / ESCALATE (人工介入)
*   `safety_report` (防线报告): 安全委员会生成的合并风险评估。
*   `final_plan` (最终方案): 获批后的分步操作流程。

#### 工具名称：`decision_cache_stats`

**描述：**
返回决策记忆缓存的统计数据，包括总条目数、活跃与过期计数，以及按决策类型（批准/驳回）的详细细分。

**返回值：**
包含缓存指标的 JSON 字符串。

#### 工具名称：`decision_cache_invalidate`

**描述：**
从缓存中手动删除特定条目。如果安全指南或试剂数据已更新，可使用此工具强制对方案进行重新评估。

**输入参数：**
| 参数 | 类型 | 是否必填 | 描述 |
| :--- | :--- | :---: | :--- |
| `plan_title` | `string` | 是 | 方案标题（用于日志）。 |
| `reagent_names` | `list[str]` | 是 | 方案中的试剂名称列表。 |
| `reagent_quantities`| `list[str]` | 是 | 试剂用量列表（例如：["10 g"]）。 |
| `objective` | `string` | 否 | 合成目标。 |
| `safety_tier` | `string` | 否 | 使用的安全等级（默认："industrial"）。 |
| `budget_usd` | `number` | 否 | 缓存审查所用的实验室预算；默认读取配置。 |
| `humidity_percent` | `number` | 否 | 缓存审查所用的相对湿度；默认读取配置。 |
| `temperature_celsius` | `number` | 否 | 缓存审查所用的室温；默认读取配置。 |
| `fume_hood_operational` | `boolean` | 否 | 缓存审查所用的通风橱状态；默认读取配置。 |

#### 工具名称：`decision_cache_prune`

**描述：**
维护工具，从 JSONL 存储中删除过期的条目以节省磁盘空间。

**输入参数：**
| 参数 | 类型 | 是否必填 | 描述 |
| :--- | :--- | :---: | :--- |
| `max_age_days` | `integer` | 否 | 覆盖默认的生存时间 (TTL)。 |

---

### 接入 Claude Desktop（以 macOS 为例）

要让您本地的 Claude Desktop 拥有 ChemConsensus 作为其私人的“安全部门”：

1. 打开您的 Claude Desktop 配置文件：
   ```bash
   nano ~/Library/Application\ Support/Claude/claude_desktop_config.json
   ```

2. 将 ChemConsensus 服务配置添加进去：
   ```json
   {
     "mcpServers": {
       "chemconsensus": {
         "command": "chemconsensus",
         "args": ["--mcp"],
         "env": {
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-你的密钥"
         }
       }
     }
   }
   ```

3. 重启 Claude Desktop。现在您能看到 ChemConsensus 工具已可用（通常是一个扳手/锤子图标）。此时，您可以直接对 Claude 喊话：*“帮我设计一个阿司匹林的合成路线，然后把它丢给 ChemConsensus 测一下，看看我那台坏掉的通风柜会不会引发危险。”*
