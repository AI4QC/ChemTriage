# ChemConsensus Architecture Docs

[English](#english) | [中文](#中文)

---

<a id="english"></a>
## 🏛️ System Architecture Guide for Chemists

ChemConsensus is built on a **Multi-Agent Adversarial Framework** using a **Propose-Critique-Refine** loop. It replaces the traditional "single LLM oracle" with a simulated Safety Department containing specialized experts. This prevents common LLM hallucinations in chemistry (like suggesting water to put out an alkali metal fire).

### 1. The Core Loop (Propose-Critique-Refine)

The system revolves around a central protocol (`src/chemconsensus/consensus/protocol.py`) which manages the lifecycle of a chemical synthesis instruction:

1.  **Propose**: The user provides an instruction (e.g., "Extract DNA with Phenol-Chloroform"). The **Planner Agent** processes this and proposes a structured step-by-step `SynthesisPlan`.
2.  **Critique**: The proposed plan is sent to the **Safety Committee** (parallel agents) who review the plan from different angles and generate independent `SafetyReport`s. This committee now includes a **Chemical Engineer** for mechanistic physical anchoring.
3.  **Refine (or Approve)**: An independent **Arbiter Agent** reads all reports. If differences exist, it forces consensus. If the safety risks are too high, it generates `RevisionDirective`s (e.g., "Must remove Phenol, must swap to Column Extraction") and sends the plan back to the **Planner** for a rewrite. If the risk is catastrophic (e.g., mixing Cyanide with Acid), it forcibly **Escalates** to a human and triggers the **IoT Safety Handshake** to disable physical hardware.

*This loop repeats up to a maximum of 3 times before timing out and escalating.*

---

### 2. The Five Agents

All agents inherit from a highly fault-tolerant `BaseAgent` class that handles rate-limiting, JSON-repair, and fallback generation.

#### 🧪 1. Planner Agent (`planner.py`)
*   **Role**: The synthesis architect.
*   **Tools Used**: The Planner has access to an academic RAG tool (`literature.py`). It searches DuckDuckGo for `arxiv.org/chemrxiv.org/doi.org` indexed papers to ground its proposed synthesis in real-world literature.
*   **Output**: A structured JSON `SynthesisPlan` containing steps, reagent quantities, conditions, equipment, and PPE needed.
*   **Temperature**: Relatively high (0.7) to encourage creative problem-solving and planning.

#### ☣️ 2. Toxicologist (`toxicologist.py`)
*   **Role**: The chemical safety officer.
*   **Tools Used**:
    *   **PubChem API**: It uses a `ReagentCache` thread-safe lock to ping the NIH PubChem API for real-time `Experimental Properties` (boiling point, flash point) and `Toxicity Data` (GHS classifications, LD50).
    *   **Sandbox Predictor** (`reaction.py`): It simulates cross-step incompatibility. For example, if Step 1 produces `HCN` gas, and Step 3 adds an oxidizer, it flags a retroactive hazard.
*   **Output**: A focused safety report emphasizing purely chemical hazards.
*   **Temperature**: Low (0.2) for strict adherence to facts.

#### 🔥 4. Chemical Engineer (`chemical_engineer.py`)
*   **Role**: The thermodynamic and kinetic safety officer.
*   **Tools Used**:
    *   **Mechanistic Simulator** (`simulator.py`): Upgraded in Phase 14 with SMARTS-based radical stability checks (detecting Azides, Peroxides, etc.) and Bond Dissociation Energy (BDE) heuristics for unknown organic species.
*   **Role specific logic**: It anchors safety reviews in physical reaction energetics rather than textual heuristics alone.
*   **Temperature**: Low (0.2).

#### 👁️ 5. VisionGuard (`vision_guard.py`)
*   **Role**: The embodied observer.
*   **Tools Used**: Multi-modal vision (Gemini 2.0/1.5 Pro). It monitors live video streams via an Edge Filter (`edge_filter.py`) to detect physical SOP violations or unsafe reagent handling.
*   **Temperature**: Low (0.1).

#### 📦 6. Logistics Manager (`logistics_manager.py`)
*   **Role**: The lab manager / procurement officer.
*   **Tools Used**:
    *   **Virtual LIMS** (`inventory.py`): It first checks the local virtual stockroom.
    *   **Web Search**: If a chemical isn't in stock, it searches DuckDuckGo for real-world pricing and regulatory status (e.g., "Is this a DEA List I chemical?").
*   **Role specific logic**: It checks the synthetic scale against the `budget` flag (e.g., "$100").
*   **Temperature**: Medium-low (0.4).

#### ⚖️ 7. Arbiter (`arbiter.py`)
*   **Role**: The final judge.
*   **Input**: The Planner's original plan + the individual reports from the Safety Committee.
*   **Constraint Checking Engine**: Before the Arbiter's LLM even runs, the Python code checks if *any* committee member flagged a `Severity.CRITICAL` issue or if the **Mechanistic Simulator** identified an explosive intermediate. If true, it bypasses the LLM and forces a hard `REJECT / ESCALATE`.
*   **Output**: Generates a `ConsensusResult` (Approve, Reject, or Escalate) and structured `RevisionDirective`s.

---

---

### 3. Laboratory Governance GUI & IoT
*   **Governance GUI** (`src/chemconsensus/gui/app.py`): A Streamlit-based control tower allowing researchers to edit synthesis steps, visualize the multi-agent debate, and provide final human authorization.
*   **IoT Safety Handshake**: Critical risks trigger an automated `emergency_shutdown` signal to lab equipment via `gateway.py` (supporting MQTT/REST).
*   **Multi-Channel Notifier**: Emergency alerts are pushed to personal WeChat accounts via **PushPlus** or **Enterprise WeChat (WeCom)** to ensure zero-latency human intervention.

---

### 4. Concurrency Optimization (`ReagentCache`)

ChemConsensus makes hundreds of API calls. To prevent rate limits, we use a `ReagentCache` layer.
Before the safety agents spawn into parallel threads (using `ThreadPoolExecutor`), the system initializes a thread-safe `ReagentCache`. When the Toxicologist needs the toxicity of "Benzene", it fetches it from PubChem and caches it. 200 milliseconds later, when the Logistics Manager needs the flash point of "Benzene", it pulls it instantly from the cache in memory, skipping the NIH API entirely.

---
<br><br>


<a id="中文"></a>
## 🏛️ 面向化学家的系统架构指南

ChemConsensus 基于**多智能体对抗框架 (Multi-Agent Adversarial Framework)** 构建，采用了**提案-批评-修正 (Propose-Critique-Refine)** 的循环机制。它摒弃了传统的“单一 LLM 全知全能”模式，转而模拟了一个包含特定领域专家的安全审查部门。这能有效防止化学领域常见的 LLM 幻觉（比如建议用水扑灭碱金属火灾）。

### 1. 核心循环 (Propose-Critique-Refine)

系统的核心基于 `src/chemconsensus/consensus/protocol.py` 协议，它管理着每次化学合成指令的生命周期：

1.  **提案 (Propose)**: 用户提供指令（例如：“使用酚-氯仿提取 DNA”）。**规划师 (Planner)** 将其处理为一个结构化的分步 `SynthesisPlan`。
2.  **批评 (Critique)**: 提议的方案会被并行发送给**安全委员会 (Safety Committee)**，后者从各自的视角审查方案。委员会现在引入了**化学工程师**以强化物理机制与热力学约束。
3.  **修正或批准 (Refine / Approve)**: 独立的**仲裁员 (Arbiter)** 阅读所有的报告。如果各方存在意见分歧，它会强制达成共识。如果风险过高，它会生成结构化的修改指令集 `RevisionDirective`（例如：“必须移除苯酚，必须换用柱提取法”），然后将方案打回给规划师进行重写。如果我们正面临灾难性风险（比如酸与氰化物混合），它会强行阻断并进行**人工升级 (Escalate)**，同时触发 **IoT 安全握手**以锁定物理设备。

*该循环至多重复 3 轮，超过则超时并转交人工处理。*

---

### 2. 五大特种智能体

所有特种智能体都继承自具有极高容错性的 `BaseAgent` 基类，该基类自带速率限制处理、JSON 解析修复以及保守降配生成机制。

#### 🧪 1. 规划师 (Planner Agent)
*   **角色定位**: 合成路线总架构师。
*   **挂载工具**: 接入学术文献检索 RAG 工具 (`literature.py`)。它通过 DuckDuckGo 限制范围检索 `arxiv.org/chemrxiv.org/doi.org` 等学术站点，以便用真实学术先例来兜底方案。
*   **核心输出**: 包含详细反应步骤、试剂用量、温度条件、硬件设备以及 PPE 的 `SynthesisPlan`。
*   **采样温度**: 较高 (0.7)，以鼓励创造性解决问题。

#### ☣️ 2. 毒理学家 (Toxicologist)
*   **角色定位**: 负责纯粹化学与毒理的安全官。
*   **挂载工具**:
    *   **PubChem API**: 利用线程安全的 `ReagentCache` 实锁，实时追踪 NIH PubChem 接口，拉取真实世界的实验物理属性（沸点、闪点）以及毒性数据（GHS 危规、LD50）。
    *   **化学沙盒验证** (`reaction.py`): 推演跨步骤化学不兼容。例如，如果实验的第 1 步产生了副产物 HCN 气体，而第 3 步加入了一种氧化剂，它能够在此刻提出回溯性危险警告。
*   **核心输出**: 极度死抠化学属性的安全风险评估报告。
*   **采样温度**: 极低 (0.2)，对客观真理保持绝对苛求。

#### 🔥 4. 化学工程师 (Chemical Engineer)
*   **角色定位**: 处理热力学与动力学安全的“硬核”专家。
*   **挂载工具**:
    *   **机制仿真器** (`simulator.py`): 在 Phase 14 中完成了重大升级，支持 SMARTS 模式匹配检测易爆结构（叠氮、过氧化物等），并引入键离解能 (BDE) 启发式算法处理未知有机物。
*   **核心输出**: 基于反应能学而非纯文本经验的安全评估。
*   **采样温度**: 极低 (0.2)。

#### 👁️ 5. 视觉护卫 (VisionGuard)
*   **角色定位**: 管辖具身观察的多模态专家。
*   **挂载工具**: 基于 Gemini 2.0/1.5 Pro 的多模态视觉。它通过边缘层过滤器 (`edge_filter.py`) 监控实验视频流，检测违规操作。
*   **采样温度**: 极低 (0.1)。

#### 📦 6. 物流与合规官 (Logistics Manager)
*   **角色定位**: 掌管库存、资金与法律红线的办公室主任。
*   **挂载工具**:
    *   **本地 LIMS 虚拟查库** (`inventory.py`): 它会首先清点本地虚拟实验试剂存库。
    *   **全局实时比价网搜**: 如果所需化学品无库存，它才会向外求助，搜索市场均价，并一并查询其法规管制状态（如：“这种材料易制毒吗？”）。
*   **采样温度**: 偏低 (0.4)。

#### ⚖️ 7. 仲裁员 (Arbiter)
*   **角色定位**: 行使最终裁决权的大法官。
*   **输入流**: 方案原稿 + 委员会的所有奏折。
*   **红线拦截引擎 (Constraint Checking)**: 在调用该智能体大模型之前，底层逻辑会预检：如果有委员会成员拉响了最高级别警报，或者**机制仿真器**识别出了易爆分子，系统将完全绕过仲裁员 LLMs，强行执行暴力的 `REJECT` 或 `ESCALATE`。
*   **核心输出**: 生成判决结果 `ConsensusResult` 及其携带的修正指令表 `RevisionDirective`。

---

---

### 3. 实验治理面板 (GUI) 与 IoT 联动
*   **实验室治理看板** (`src/chemconsensus/gui/app.py`): 基于 Streamlit 打造的“数字孪生”控制中心。支持分步合成计划编辑、共识对抗过程可视化，以及最终的人为授权覆盖。
*   **IoT 安全握手**: 当仲裁结果为 `ESCALATE` 时，系统会通过 `gateway.py` 向实验平台发送紧急断电/降温信号（支持 MQTT/REST）。
*   **多渠道告警**: 通过 **PushPlus** 或**企业微信**实时将险情推送到研究员手机，确保危机时刻人为干预“零延迟”。

---

### 4. 多线程极速并发与锁机制 (`ReagentCache`)

系统跑一次完整的审查动辄发起几十上百起 API 请求。为了避免被 NIH 封锁并降本增效，我们引入了 `ReagentCache` 层。
Before the safety agents spawn into parallel threads (using `ThreadPoolExecutor`), the system initializes a thread-safe `ReagentCache`. When the Toxicologist needs the toxicity of "Benzene", it fetches it from PubChem and caches it. 200 milliseconds later, when the Logistics Manager needs the flash point of "Benzene", it pulls it instantly from the cache in memory, skipping the NIH API entirely.
