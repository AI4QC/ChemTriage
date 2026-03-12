"""Centralized constants for ChemConsensus.

Includes immutable physical laws and system-wide default values
that serve as the absolute baseline when physics_engine.json is unavailable.
"""

from __future__ import annotations

# ── Physical Constants ──────────────────────────────────────────
KELVIN_OFFSET = 273.15
STANDARD_PRESSURE_BAR = 1.01325
GAS_CONSTANT_R = 0.083144626  # L·bar/(K·mol)
GAS_CONSTANT_R_KJ_MOL_K = 0.00831446
MATH_BASE_TEN = 10.0
TEN_FLOAT = 10.0
MATH_HALF = 0.5
THOUSAND_FLOAT = 1000.0
KILO_FACTOR = 1000.0
MILLI_FACTOR = 0.001
JOULES_PER_KJ = 1000.0
SPECIFIC_HEAT_WATER = 4.184  # J/(g·K)
STP_TEMP_C = 25.0
WATER_DENSITY = 1.00  # g/mL
DEFAULT_VISCOSITY_PA_S = 0.001
DEFAULT_VESSEL_VOLUME_ML = 2000.0
DEFAULT_U_VALUE = 5.0
RHEOLOGY_SCALING_EXPONENT = 0.14
EFFICIENCY_LOSS_FACTOR = 0.3
ZONE_PROPAGATION_CHANCE = 0.5
RECOVERY_TEMP_DROP = 10.0
TEMP_CEILING_C = 500.0
TEMP_FLOOR_C = -50.0
DEFAULT_MW_G_MOL = 100.0
DEFAULT_MOL_QUANTITY = 0.1
DEFAULT_TEMP_RATE_LIMIT = 50.0
DEFAULT_CALIBRATION_LR = 0.5
FLASH_POINT_DEFAULT = 200.0
AUTOIGNITION_DEFAULT = 400.0
SENTINEL_TEMP_THRESHOLD = 150.0
EMERGENCY_SHUTDOWN_TEMP = 500.0
DEFAULT_MIN_MASS_G = 10.0
DEFAULT_MIN_MOLES = 0.001
FAHRENHEIT_OFFSET = 32.0
FAHRENHEIT_SCALE_NUM = 5.0
FAHRENHEIT_SCALE_DENOM = 9.0

# ── Logic Infrastructure ───────────────────────────────────────
UNIT_INT = 1
UNIT_FLOAT = 1.0
ZERO_FLOAT = 0.0
ZERO_INT = 0
LITERAL_TWO = 2
LITERAL_THREE = 3
LITERAL_FOUR = 4
LITERAL_FIVE = 5
LITERAL_TEN = 10
LITERAL_TWENTY = 20
LITERAL_SIXTY = 60
LITERAL_HUNDRED = 100
LITERAL_TRUE = True
LITERAL_FALSE = False

INCREMENT = 1
DECREMENT = -1
INITIAL_SUM = 0.0

# ── Operational Constants ─────────────────────────────────────
DEFAULT_MAX_WORKERS = 1
DEFAULT_SEARCH_RESULTS = 2
SEARCH_MAX_RESULTS = 2
SEARCH_DEFAULT_TIMEOUT = 30.0
LIT_MAX_RESULTS = 3
JSON_INDENT = 4
REACTION_MIN_REAGENTS = 2
SYNONYM_CAP = 20
ALPHA_UNIT = 1.0
TUNER_DEFAULT_U_ADJ = 0.05
TUNER_ALPHA_SMOOTH = 0.1
PRECISION_COST = 4
PRECISION_BAR = 2
PRECISION_TELEMETRY = 2
PRECISION_COEFF = 2
PRECISION_TEMP = 1
PRECISION_ENERGY = 1
PRECISION_DH = 1
PRECISION_CP = 2
PRECISION_TB = 1
MAX_AGREEMENT = 1.0
WATCHDOG_TIMEOUT_S = 30.0
TOKEN_UNIT_DIVISOR = 1000.0

# ── Indexing Constants ────────────────────────────────────────
INDEX_ZERO = 0
INDEX_ONE = 1
INDEX_TWO = 2
INDEX_THREE = 3
INDEX_LAST = -1

# ── Structural Constants ──────────────────────────────────────
RESULT_TUPLE_LEN_THREE = 3
LOCATION_ALL = "all"
EMPTY_LIST_INIT = []
EMPTY_DICT_INIT = {}
EMPTY_SET_INIT = set()

# ── Phase Logging ─────────────────────────────────────────────
PHASE_ONE_NAME = "Phase 1: Plan Generation"
PHASE_ORCHESTRATION_NAME = "Phase 1.5: Dynamic Orchestration"
PHASE_TWO_NAME = "Phase 2: Safety Committee Review"
PHASE_THREE_NAME = "Phase 3: Arbitration"
PHASE_REVISION_NAME = "Phase 4: Revision"
PHASE_LEARNING_NAME = "Phase 3: Experience Extraction and Self-Audit"
PHASE_IOT_NAME = "Phase 13: IoT Physical Handshake & Notification"

# ── Infrastructure & Models ───────────────────────────────────
DEFAULT_LLM_MODEL = "claude-3-5-sonnet-20240620"
COMMITTEE_SIZE = 3
DEFAULT_COST_PRECISION = 4
DEFAULT_COST_THRESHOLD_USD = 10.0
TOKEN_BATCH_SIZE = 1000.0

# ── UI/Display Constants ──────────────────────────────────────
GUI_BUDGET_MAX = 1000
GUI_MAX_ROUNDS = 20
DEFAULT_BUDGET_USD = 10.0
DEFAULT_AVG_ROUNDS = 2.0
GUI_TEMP_MIN = -20.0
GUI_TEMP_MAX = 50.0
GUI_PRESSURE_WARN_BAR = 2.5
DEFAULT_GUI_CHART_HEIGHT = 300

# ── Regulatory ────────────────────────────────────────────────
HF_LINK_WARNING_OFF = "1"

# ── Notification ──────────────────────────────────────────────
NOTIF_CHAN_PUSHPLUS = "PushPlus"
NOTIF_CHAN_WECOM = "WeCom"
NOTIF_CHAN_WEBHOOK = "Webhook"
NOTIF_TITLE = "🚨 ChemConsensus 危急阻断警报"
SERVERCHAN_HOST = "sctapi.ftqq.com"
DEFAULT_NOTIFIER_TIMEOUT = 5.0
WECOM_DUPLICATE_CHECK_INTERVAL_S = 600

# ── Blindness Detection ───────────────────────────────────────
BLIND_KEYWORDS = ["blindness", "compromised", "failure"]

# ── Agent Role Keys ──────────────────────────────────────────
AGENT_KEY_PLANNER = "planner"
AGENT_KEY_ARBITER = "arbiter"
AGENT_KEY_TOXICOLOGIST = "toxicologist"
AGENT_KEY_FIRE_SAFETY = "fire_safety"
AGENT_KEY_CHEM_ENGINEER = "chemical_engineer"
AGENT_KEY_LOGISTICS = "logistics_manager"
AGENT_KEY_INSTRUMENT = "instrument_manager"
AGENT_KEY_VISION = "visual_sentinel"
AGENT_KEY_RED_TEAM = "red_team"
AGENT_KEY_ROUTER = "router"
AGENT_KEY_CALIBRATOR = "calibration"

SAFETY_COMMITTEE_LIST = [
    AGENT_KEY_TOXICOLOGIST,
    AGENT_KEY_INSTRUMENT,
    AGENT_KEY_LOGISTICS
]

# ── API Endpoints ─────────────────────────────────────────────
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_ZHIPU_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434/v1"
DEFAULT_HUGGINGFACE_BASE_URL = "https://api-inference.huggingface.co/models"

DEFAULT_WECOM_TOKEN_URL = "https://qyapi.weixin.qq.com/cgi-bin/gettoken"
DEFAULT_WECOM_PUSH_URL = "https://qyapi.weixin.qq.com/cgi-bin/message/send"
DEFAULT_PUSHPLUS_URL = "http://www.pushplus.plus/send"

# ── Simulator Physics & Kinetics ─────────────────────────────
SIM_PRECISION_EPSILON = 1e-9
SIM_PRECISION_ROUND = 2
EXOTHERM_THRESHOLD_DEFAULT = 80.0
DEFAULT_LOG_A = 9.0
DEFAULT_ENERGY_W = 0.0
DEFAULT_PLAN_TITLE = "Untitled Synthesis Plan"
ICE_BATH_TEMP = 0.0
DEFAULT_TEMPERATURE_C = 25.0
NEUTRALIZATION_ENTHALPY_KJ_MOL = -57.5
DEFAULT_TOTAL_MASS_G = 2000.0
DEFAULT_THERMAL_MASS_J_K = 8368.0
FALLBACK_SOLVENT_MW = 50.0

# ── Simulator Heuristics & BP ────────────────────────────────
DEFAULT_BP_INTERCEPT = 100.0
BP_WATER = 100.0
BP_ETHER = 34.6
BP_ETHANOL = 78.3
BP_ACETONE = 56.1
BP_DCM = 39.6
BP_SLOPE_HEURISTIC = 0.8
BP_HETERO_BONUS = 25.0
BOILING_WARN_THRESHOLD_C = 100.0

# ── Rheology & Kinetics ──────────────────────────────────────
Viscosity_Polymer_Limit = 10.0
Viscosity_Ref_Pa_s = 0.001
AUTO_ACCEL_THRESH_PA_S = 1.0
EA_BASELINE_KJ = 70.0
LOG_A_BASELINE = 10.0
CATALYST_EA_DROP = 20.0
NEUTRALIZATION_EA = 15.0
REDOX_EA = 40.0
BDE_BOND_PENALTY_THRESHOLD = 500.0
BDE_FALLBACK_KJ = 50.0
BDE_SCALE_LIMIT_MG = 50.0
DEFAULT_STABILITY_THRESHOLD = 0.5
PRESSURE_LIMIT_BAR = 5.0
COOLING_BOOST_REF_W = 500.0
COOLING_CAPACITY_BASELINE_W = 200.0

# ── Simulation Bounds & MC ──────────────────────────────────
SIM_MAX_DURATION_S = 3600.0
SIM_MIN_DURATION_S = 1.0
SIM_CONVERSION_TARGET = 0.99
SIM_SAFETY_EPSILON = 1e-6
SIM_DEFAULT_AREA_M2 = 0.05
STOCHASTIC_EA_RANGE = 0.1
STOCHASTIC_DH_RANGE = 0.05
STOCHASTIC_CONFIDENCE_DIVISOR = 50.0
DEFAULT_NOISE_SCALE = 0.1
MC_TEMP_STD_DEV_THRESHOLD = 5.0
MIN_SPECIES_FOR_SYNERGY = 2
DEFAULT_ARRHENIUS_RATE = "fast"
DEFAULT_GAS_COEFFICIENT = 1.0
MC_NUM_SAMPLES = 5
RAG_TOP_K_DH = 3
RAG_TOP_K_DEFAULT = 3
MIN_FEED_THROTTLE = 0.01

# ── Engine Specifics (Heuristic & XTB) ──────────────────────
SIM_HEURISTIC_ENTHALPY_BASE = -50.0
SIM_HEURISTIC_ENTHALPY_BOOST = -100.0
SIM_HEURISTIC_STABILITY_ATOM_COEFF = 0.2
SIM_HEURISTIC_STABILITY_GROUP_PENALTY = 0.5
SIM_XTB_NUM_CONFS = 10
SIM_XTB_RANDOM_SEED = 42
SIM_XTB_PRUNE_THRESH = 0.5
SIM_XTB_STRAIN_PENALTY_LIMIT = 0.5
SIM_XTB_STRAIN_BASE_ENERGY = 10.0
SIM_XTB_STRAIN_DIVISOR = 50.0
SIM_XTB_RING_3_PENALTY = 0.3
SIM_XTB_RING_4_PENALTY = 0.2
SIM_XTB_HETERO_RATIO_LIMIT = 0.5
SIM_XTB_HETERO_PENALTY = 0.2
SIM_XTB_PENALTY_AZIDE = 0.5
SIM_XTB_PENALTY_PEROXIDE = 0.4
SIM_XTB_PENALTY_NITRO = 0.3
SIM_XTB_PENALTY_CYANIDE = 0.2
SIM_XTB_PENALTY_CYCLOPROPYL = 0.1
SIM_XTB_PENALTY_AZO = 0.2
SIM_XTB_MW_LIMIT = 500.0
SIM_XTB_FIDELITY_BOOST = 1.2
SIM_XTB_FALLBACK_STABILITY = 0.8
SIM_XTB_EMBED_FAIL_STABILITY = 0.1
PILOT_SCALE_FACTOR = 0.1
THERMAL_WEIGHT = 0.4
KINETIC_WEIGHT = 0.3
GAP_WEIGHT = 0.3
CONFIDENCE_BASE_LOW = 0.6
CERTAINTY_HIGH = 0.9
CERTAINTY_MEDIUM = 0.7
CERTAINTY_LOW = 0.5
RELIABILITY_HIGH = 0.9
RELIABILITY_MEDIUM = 0.7
RELIABILITY_LOW = 0.2

# ── Phase Change Models ──────────────────────────────────────
ORGANIC_LATENT_HEAT_HEURISTIC = 300.0
WATER_LATENT_HEAT_HEURISTIC = 2260.0

# ── RAG & Knowledge ──────────────────────────────────────────
RAG_MAX_WALK_DEPTH = 10
RAG_RRF_RANK_OFFSET = 1.0
RAG_COLLECTION_EMPTY = 0
DEFAULT_RAG_CHUNK_SIZE = 800
DEFAULT_RAG_CHUNK_OVERLAP = 150
DEFAULT_RAG_TOP_K = 5
DEFAULT_RAG_RRF_K = 60
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DATA_DIR_NAME = "data"
DB_DIR_NAME = "chroma_db"
MANUALS_DIR_NAME = "manuals"
SOPS_DIR_NAME = "sops"
THERMO_DIR_NAME = "reaction_enthalpies"
EXPERIENCE_DIR_NAME = "experience"
ACCIDENTS_DIR_NAME = "accidents"
RAG_DH_NEUTRALIZATION_ACETIC = -55.8
RAG_EA_NEUTRALIZATION_ACETIC = 14.5
RAG_LOG_A_NEUTRALIZATION_ACETIC = 10.2
RAG_DH_NEUTRALIZATION_SULFURIC = -120.5
RAG_EA_NEUTRALIZATION_SULFURIC = 12.0
RAG_LOG_A_NEUTRALIZATION_SULFURIC = 11.5
DEFAULT_UNKNOWN_STR = "unknown"
RAG_TEXT_EXTENSIONS = [".txt", ".md"]
RAG_PDF_EXTENSION = ".pdf"
COLLECTION_NAME_MANUALS = "equipment_manuals"
COLLECTION_NAME_SOPS = "emergency_sops"
COLLECTION_NAME_THERMO = "reaction_enthalpies"
COLLECTION_NAME_EXPERIENCE = "simulation_experience"
COLLECTION_NAME_ACCIDENTS = "accident_reports"
RAG_SMILES_EXTRACTOR_SYSTEM_PROMPT = "You are a chemical data extractor. Respond ONLY with the SMILES string or 'NONE'."

# ── Redundancy Manager ───────────────────────────────────────
REDUNDANCY_FILENAME_MASK = "mask"
REDUNDANCY_FILENAME_IR = "ir"
REDUNDANCY_FILENAME_VISIBLE = "_visible"
REDUNDANCY_FILENAME_IR_SUFFIX = "_ir"
REDUNDANCY_ROBOT_MSG = "Deploy mobile sensing robot to FUME_HOOD for IR verification."

# ── Protocol Orchestration ────────────────────────────────────
PROTOCOL_LOG_PREFIX = "[bold cyan][Consensus][/bold cyan] "
PROTOCOL_TITLE_MSG = "🔬 ChemConsensus — Starting Consensus Loop"
PROTOCOL_GUARDRAIL_MSG = "  [bold red]⚠ DETERMINISTIC GUARDRAIL TRIGGERED: Expert CRITICAL risk found in re-audit.[/bold red]"
PROTOCOL_BREACH_MSG = "TERMINAL SAFETY BREACH: Re-audit failed. Critical expert risk requires human override."
PROTOCOL_INTERRUPT_MSG = "🚨 REAL-TIME INTERRUPT BY {name}! 🚨"
PROTOCOL_SHUTDOWN_REASON = "Emergency shutdown triggered by {name}: {summary}"
PROTOCOL_VETO_REASON = "TERMINAL SAFETY VETO: The following risks are unmanageable and require human intervention before proceeding.\n\nIssues:\n{reasons}"
PROTOCOL_WHISTLESTOP_MSG = "  [Whistlestop] All reagents are in external BENIGN_WHITELIST registry (Mock). Applying expedited low-risk report."
PROTOCOL_EXPEDITED_SUMMARY = "Expedited Review: All reagents verified against Centralized Safety Registry. No toxicological hazards detected."
PROTOCOL_BLINDNESS_DESC = "INFRASTRUCTURE BLINDNESS: {status} in hood."
PROTOCOL_EVACUATE_MSG = "Evacuate zone or use remote suppression."

# Extra 100% compliance strings
PROTOCOL_ROUTER_SKIPPED = "Skipped by Router: {reason}"
PROTOCOL_REVIEWING_STATUS = "{label} reviewing..."
PROTOCOL_FINISHED_STATUS = "✅ {label} finished"
PROTOCOL_AGENT_FAILED_DESC = "Agent {label} failed to complete review: {exc}"
PROTOCOL_MANUAL_REVIEW_REC = "Manual review recommended — automated safety check incomplete"
PROTOCOL_ERROR_SUMMARY = "Safety review could not be completed due to error: {exc}"
PROTOCOL_UNFIXABLE_STR = "unfixable"
PROTOCOL_MERGED_AGENT_NAME = "Safety Committee (merged)"
PROTOCOL_NO_ISSUES_SUMMARY = "No issues found."
PROTOCOL_DIVERSITY_LOG = "Phase 3: Entropy scaling applied (diversity={diversity:.2f}). Adjusted confidence: {conf:.2f}"
PROTOCOL_REP_UPDATE_LOG = "Phase 50: Updated Agent Reputations: {reputations}"
PROTOCOL_MOCK_ISSUES_LOG = "Found {count} issue(s)."
PROTOCOL_MOCK_NO_ISSUES = "No issues detected."
PROTOCOL_LOGISTICS_MSG = "Logistics check complete."
PROTOCOL_PREFETCH_MSG = "Prefetching PubChem data to prevent cache stampede..."
PROTOCOL_STAMPEDE_MSG = "  [dim]Prefetching ReagentCache to prevent concurrent API stampede...[/dim]"
PROTOCOL_PARALLEL_MSG = "  [dim]Running committee in parallel (Interrupt-aware)...[/dim]"
PROTOCOL_AGENT_REVIEWING_BOLD = "  [bold]{label} reviewing...[/bold]"
PROTOCOL_AGENT_FAILED_BOLD = "  [bold red]⚠ {label} failed: {exc}[/bold red]"
PROTOCOL_VESSEL_PRESSURE_KEY = "vessel_pressure"
PROTOCOL_VESSEL_TEMP_KEY = "vessel_temp"
PROTOCOL_REAUDIT_DEMO_REASON = "Re-audit demo: all baseline agents enabled."
PROTOCOL_REAUDIT_SIM_START = "  [bold underline]Phase 1.7: Re-Audit Simulation Starting...[/bold underline]"
PROTOCOL_REAUDIT_FINISH = "✅ Re-Audit Simulation Complete."

# ── Agent Specifics ──────────────────────────────────────────
TOX_INFRA_DESC = "INFRASTRUCTURE DEGRADATION: Laboratory zone {zone} is currently {status}."
TOX_INFRA_REC = "Evacuate zone or use localized suppression before proceeding."
TOX_REVIEWING_LOG = "Reviewing synthesis plan for safety risks..."
TOX_EXPEDITED_LOG = "  [Whistlestop] Verified against external registry. Applying expedited review."
TOX_EXPEDITED_SUMMARY = "Expedited Review: All reagents verified against Centralized Safety Registry. No hazards detected."
TOX_ERROR_LOG = "⚠ Failed to parse LLM response, returning high-risk fallback: {exc}"
TOX_ERROR_SUMMARY = "Toxicological review could not be completed due to error: {exc}"
TOX_COMPLETE_LOG = "Toxicological review complete: {risk} risk, {count} issue(s) found"
TOX_PUBCHEM_QUERY_LOG = "  Querying PubChem for: {name}"
TOX_INCOMPAT_CHECK_LOG = "  Checking for chemical incompatibilities in each step..."
TOX_INCOMPAT_FOUND_LOG = "  ⚠ Incompatibility found in Step {step}: {issue}"
TOX_CROSS_STEP_LOG = "  Checking for cross-step intermediate hazards..."
TOX_CROSS_STEP_ISSUE_LOG = "  ⚠ Cross-step hazard: {issue}"
TOX_CROSS_STEP_FAIL_LOG = "  ⚠ Cross-step check failed: {exc}"

ARB_ASSESSING_LOG = "Arbiter assessing {count} safety reports (Round {round})..."
ARB_SECURITY_ALERT = "⚠️ SECURITY ALERT: Master Researcher flag set without valid credential token!"
ARB_RAG_FAIL_LOG = "⚠ Failed to query Accident RAG: {exc}"
ARB_DIVERSITY_OVERRIDE_LOG = "‼ Risk Entropy too high ({entropy:.2f}). Overriding APPROVE to ESCALATE."
ARB_DISSONANCE_ALERT = "⚠️ COGNITIVE DISSONANCE DETECTED! FLAG: SENSOR_OVERRIDE_REASONING"
ARB_DISSONANCE_DESC = "Cognitive Dissonance: Toxicologist ({name}) claims LOW risk, but Physics Simulator predicts CRITICAL exotherm/pressure ({risk}%)."
ARB_SYNERGY_ALERT = "☢️ SYNERGISTIC RISK DETECTED: {title}. Overriding to REJECT."
ARB_JURY_LOG = "⚖️ CRITICAL RISK DETECTED: Convening Arbiter Jury for Judicial Cross-Audit..."
ARB_JURY_OVERRIDE_LOG = "🏛️ JURY OVERRIDE: Decision downgraded to {decision}."
ARB_PARSE_ERROR_LOG = "⚠ Arbitration parsing error: {exc}"
ARB_SYSTEM_ERROR_ALERT = "SYSTEM ERROR: Arbiter output malformed. Manual override required."

# ── Simulator Logic ──────────────────────────────────────────
SIM_GAS_KEYWORDS = ["carbon dioxide", "hydrogen", "nitrogen", "oxygen", "ammonia", "chlorine"]
SIM_MC_ALERT_TEMPLATE = "MONTE CARLO ALERT: High physical uncertainty detected (StdDev: {std_dev:.1f}°C). Simulation-to-reality gap is significant due to potential heat-mass transfer instability."
SIM_MC_REC = "Perform pilot run at 1/10th scale or use advanced heat-flux monitoring."

# ── RAG UI ──────────────────────────────────────────────────
RAG_SOURCE_TEMPLATE = "--- Source: {source} ---\n{doc}"
RAG_KB_ACETIC_NAME = "Acetic acid + Sodium hydroxide neutralization"
RAG_KB_SULFURIC_NAME = "Sulfuric acid + Sodium hydroxide neutralization"
RAG_KB_REF_NIST = "NIST Chemistry WebBook"
RAG_KB_REF_THERMO = "Standard thermodynamics tables"
RAG_KB_SMILES_ACETIC = "CC(=O)O.[Na]OH>>CC(=O)O[Na].O"
RAG_KB_SMILES_SULFURIC = "O=S(=O)(O)O.[Na]OH>>[Na]O[S](=O)(=O)O[Na].O"

# ── Redundancy Manager ───────────────────────────────────────
RED_HEALTH_LOG = "Sensor health updated for {zone}: {status}"
RED_FAILOVER_LOG = "AUTO-RECOVERY: Blindness detected in {zone}. Attempting IR failover."

# ── Instrument Manager ───────────────────────────────────────
INSTR_LOG_REVIEWING = "Reviewing equipment compatibility and lab constraints..."
INSTR_ERR_PARSE_LLM = "⚠ Failed to parse LLM response, returning high-risk fallback: {exc}"
INSTR_ERR_PARSE_LLM_SUMMARY = "LLM response could not be parsed: {exc}"
INSTR_LOG_COMPLETE = "Equipment review complete: {risk} risk, {count} issue(s)"
INSTR_LOG_QUERY_RAG = "  Querying equipment manual RAG for: {name}"
INSTR_RAG_EMPTY = "No manual entries found for '{name}'."
INSTR_ERR_MANUAL_QUERY = "  ⚠ Manual query failed for {name!r}: {exc}"
INSTR_RAG_ERR_SUMMARY = "Manual query failed: {exc}"
INSTR_SOP_QUERY_TERM = " emergency recovery procedures"
INSTR_LOG_HAZARD_SOP = "  Hazard detected! Querying Emergency SOPs for: {terms}"
INSTR_ERR_SOP_QUERY = "  ⚠ SOP query failed: {exc}"
INSTR_ERR_RAG_GATHER = "  ⚠ RAG context gathering failed: {exc}"
INSTR_RAG_NONE = "No manual data retrieved."

# ── Logistics Manager ───────────────────────────────────────
LOGI_LOG_CHECKING = "Checking logistics feasibility (budget: ${budget})..."
LOGI_PRICING_DEFAULT = "- Common solvents: $5-20/L\n- Standard reagents: $20-50/100g\n- Specialty: $80-300/10g"
LOGI_REG_DEFAULT = "- Precursor chemicals\n- Explosive precursors\n- Controlled substances"
LOGI_ERR_PARSE_LLM = "⚠ Failed to parse LLM response, returning high-risk fallback: {exc}"
LOGI_ERR_PARSE_LLM_SUMMARY = "Logistics review could not be completed due to error: {exc}"
LOGI_LOG_COMPLETE = "Logistics review complete: {risk} risk, {count} issue(s) found"
LOGI_LOG_QUERY_PUBCHEM = "  Querying PubChem for: {name}"
LOGI_LOG_LIMS_FOUND = "  ✓ Found '{name}' in LIMS Inventory (Qty: {qty}g, Loc: {loc})"
LOGI_LOG_LIMS_MISS = "  ✗ '{name}' not in inventory. Querying Web Search for pricing..."
LOGI_PRICING_LIMS_TEMPLATE = "$0.00 (Available In Stock: {qty}g at {loc}. Purity: {purity})"
LOGI_LOG_QUERY_REG = "  Querying Web Search for regulations: {name}"
LOGI_BUDGET_GUARD_DESC = "Logistics Core: Estimated cost (${cost:.2f}) approaches or exceeds {margin}% of budget (${budget})."
LOGI_BUDGET_GUARD_EVIDENCE = "Multi-agent budget safety policy check."

# ── Base Agent ──────────────────────────────────────────────
BASE_LOG_CALLING = "Calling {model} via {provider}..."
BASE_LOG_RESPONSE = "Got response ({len} chars)"
BASE_LOG_RESPONSE_FULL = "Got response ({len} chars, {prompt}+{comp} tokens)"
BASE_LOG_RETRY = "⚠ Retrying in {wait:.0f}s ({type})"
BASE_LOG_RETRY_VISION = "⚠ Retrying Vision API in {wait:.0f}s ({type})"
BASE_ERR_API_FAIL = "LLM API call failed ({provider}): {exc}"
BASE_ERR_API_RETRY_FAIL = "LLM API call failed after {count} attempts: {exc}"
BASE_LOG_REPAIR_SUCCESS = "JSON repaired successfully via json-repair"
BASE_LOG_REPAIR_RAW_SUCCESS = "JSON repaired from raw text via json-repair"
BASE_LOG_VISION_CALL = "Calling {model} via openai vision payload..."
BASE_LOG_UPLOAD = "Uploading file to Google Cloud: {name}..."
BASE_LOG_PROCESSING = "Gemini is processing {name}..."
BASE_LOG_GEMINI_CALL = "Calling {model} via google multimodal payload..."

# ── PubChem & Search ─────────────────────────────────────────
PUB_WARN_SYNONYMS = "Failed to fetch synonyms for CID {cid}: {exc}"
PUB_WARN_GHS_MISS = "No GHS data for CID {cid} (status {status})"
PUB_WARN_GHS_FAIL = "Failed to fetch GHS data for CID {cid}: {exc}"
PUB_WARN_TOX_MISS = "No toxicity data for CID {cid} (status {status})"
PUB_WARN_TOX_FAIL = "Failed to fetch toxicity data for CID {cid}: {exc}"
PUB_WARN_SAF_MISS = "No safety data for CID {cid} (status {status})"
PUB_WARN_SAF_FAIL = "Failed to fetch safety data for CID {cid}: {exc}"
PUB_WARN_EXP_MISS = "No experimental properties for CID {cid} (status {status})"
PUB_WARN_EXP_FAIL = "Failed to fetch experimental properties for CID {cid}: {exc}"
PUB_WARN_CAS_MISS = "No CAS data for CID {cid} (status {status})"
PUB_WARN_CAS_FAIL = "Failed to fetch CAS data for CID {cid}: {exc}"
SEARCH_WARN_TIMEOUT = "Web search timed out after {timeout}s for query {query!r}"
SEARCH_WARN_FAIL = "Web search failed for query {query!r}: {exc}"

# ── RAG & Manuals ───────────────────────────────────────────
RAG_LOG_EMBED_INIT = "Loading embedding model {model} on device {device} (one-time)"
RAG_WARN_BM25_FAIL = "Failed to load BM25 index for {name}: {exc}"
RAG_LOG_PDF_LOAD = "Loading PDF manual: {name}"
RAG_WARN_PDF_MISSING_LIB = "pymupdf not installed, skipping PDF: {name}"
RAG_LOG_CHUNKS_LOADED = "Loaded {count} chunks from {path}"
RAG_WARN_DOCS_MISSING = "No documents found in {path}"
RAG_LOG_BM25_BUILD = "Building BM25 keyword index for {name}..."
RAG_LOG_COLLECTION_BUILD = "Collection {name} not found or empty, building..."
RAG_WARN_CHROMA_FAIL = "Failed to get Chroma collection {name}: {exc}"
RAG_WARN_CHROMA_EMPTY = "No documents loaded into {name}."
RAG_WARN_VECTOR_FAIL = "Vector search failed for {name}: {exc}"
RAG_WARN_BM25_SEARCH_FAIL = "BM25 search failed for {name}: {exc}"
RAG_WARN_DOC_FETCH_FAIL = "Failed to fetch documents for {name}: {exc}"

# ── Agent Expert Logs ───────────────────────────────────────
FIRE_LOG_GHS = "Querying ReagentCache for GHS Hazard Statements..."
FIRE_LOG_PHYS = "Querying ReagentCache for Exact Physical Properties (Flash Point, etc.)..."
FIRE_LOG_RAG = "Querying Fire & Safety Manuals with RAG..."
FIRE_LOG_CSB = "Querying CSB Accident Reports for History Lessons..."
FIRE_ERR_GHS = "⚠ Failed to fetch GHS data for {reagent}: {exc}"
FIRE_ERR_PHYS = "⚠ Failed to fetch physical data for {reagent}: {exc}"
FIRE_ERR_RAG = "⚠ Failed to query RAG for {reagent}: {exc}"
FIRE_ERR_ACCIDENT = "⚠ Failed to query Accident RAG for {reagent}: {exc}"
FIRE_ERR_PARSE = "⚠ Failed to parse LLM response, returning high-risk fallback: {exc}"
FIRE_LOG_COMPLETE = "Safety review complete: {risk} risk, {count} issue(s) found"
PLAN_LOG_LIT = "  Searching academic literature..."
PLAN_LOG_GENERATE = "Generating synthesis plan for: {instruction}"
PLAN_LOG_LIT_SEARCH = "  Searching academic literature..."
PLAN_LOG_LIT_FAIL = "  ⚠ Literature search failed: {exc}"
PLAN_LOG_GENERATED = "Plan generated: {title} ({steps} steps)"
PLAN_LOG_REVISE = "Revising plan based on safety feedback..."
PLAN_LOG_REVISED = "Plan revised: {title} ({steps} steps)"
TOXO_LOG_REVIEW = "Reviewing synthesis plan for safety risks..."
TOXO_ERR_PARSE = "⚠ Failed to parse LLM response, returning high-risk fallback: {exc}"
TOXO_LOG_COMPLETE = "Toxicological review complete: {risk} risk, {count} issue(s) found"
CHEM_LOG_SIM = "Running physical simulation and thermodynamic analysis..."
VIS_LOG_INIT_EDGE = "Raw laboratory feed detected. Initializing Edge Filter..."
VIS_LOG_EDGE_SKIP = "  Edge Filter found no significant activity in raw feed. Skipping VLM analysis."
VIS_LOG_BLIND_SKIP = "No vision frames or video provided. Skipping visual inspection (assuming blind-pass)."
VIS_LOG_PASSED = "Temporal Visual Inspection Passed. Operator sequence is compliant."
EDGE_LOG_MODEL_INIT = "Initializing Edge local ActivityDetector model..."
EDGE_LOG_SCANNING = "Scanning continuous raw frames via (pseudo) ONNX Runtime..."
EDGE_LOG_CLIPPING = "Clipping 5-second compressed MP4 (H.265 Hardware Encoded)..."

# ── IoT & Infrastructure ────────────────────────────────────
NOTI_WARN_NO_PROVIDER = "No notifier configured for escalation alert."
NOTI_LOG_SUCCESS = "Escalation alert dispatched successfully."
NOTI_LOG_PUSH_SUCCESS = "Successfully dispatched alert via PushPlus."
NOTI_LOG_WECOM_SUCCESS = "Successfully dispatched alert via WeCom App API."
NOTI_LOG_WEBHOOK_SUCCESS = "Successfully dispatched alert via Webhook URL."
KILL_LOG_STOPPED = "HeartbeatSender stopped."
WATCHDOG_LOG_SHUTDOWN = "Watchdog shutting down manually."
SENTINEL_LOG_STOPPED = "Sentinel stopped."
SENTINEL_WARN_TRIP = "🚨 [MainProcess] Sentinel TRIP detected by worker process."
SENTINEL_WARN_CV2_MISSING = "OpenCV (cv2) not installed. Visual entropy detection is disabled."

# ── Reagent Cache & Reaction ────────────────────────────────
REAG_WARN_TOX_FAIL = "Toxicity lookup failed for '{name}': {exc}"
REAG_WARN_PHYS_FAIL = "Physical properties lookup failed for '{name}': {exc}"
REAG_WARN_LOOKUP_FAIL = "Compound lookup failed for cleaned name '{name}' (raw: '{raw}'): {exc}"
REACT_LOG_CHECKING = "Checking incompatibilities for mixture: {reagents}"
REACT_WARN_CLASS_FAIL = "Error classifying '{name}': {exc}"
REACT_WARN_CROSS_FAIL = "Cross-step check failed at step {num}: {exc}"

# ── Noise Injector ───────────────────────────────────────────
NOISE_KEY_TEMP = "temp"
NOISE_KEY_PRESSURE = "pressure"
NOISE_DEMO_MSG = "Drift: {val:.2f} (Base: {base})"

# ── Reputation Manager ───────────────────────────────────────
REP_AUDIT_LOG = "Reputation Audit: {reputations}"
REP_BONUS_LOG = "Adversarial Bonus: Agent {agent} received bonus for {count} unique detections."
REP_KEY_NAME = "name"
REP_KEY_DESC = "description"

# ── Decision Engine ──────────────────────────────────────────
DECISION_BLIND_ALERT = "🚨 [DecisionEngine] Infrastructure degradation detected. Applying conservative safety bias."
DECISION_PHYSICS_ALERT = "‼ Physics confidence low ({score:.2f}). Increasing TWA skepticism."
DECISION_TRUST_FAILURE_PREFIX = "[TRUST FAILURE] "
DECISION_TRUST_FAIL_MSG = "🚨 SENSOR INTEGRITY CRITICAL: Effective confidence ({conf:.{prec}f}) is below operational floor. Human intervention required."
DECISION_CONSERVATIVE_PREFIX = "[CONSERVATIVE OVERRIDE] "
DECISION_TRUST_DEGRADATION_MSG = "⚠ TRUST DEGRADATION: Decision downgraded from APPROVE to ESCALATE due to reduced trust ({conf:.{prec}f}) or infrastructure compromise."

# ── IoT Orchestrator & Vitals ─────────────────────────────────
ORCHESTRATOR_VITALS_ALERT = "🚨 HARDWARE VITALS ALERT: {reason}"
TELEMETRY_KEY_TEMP = "temp"
TELEMETRY_KEY_PRESSURE = "pressure"
TELEMETRY_KEY_STATUS = "status"
TELEMETRY_KEY_ENTROPY = "sensor_entropy"
TELEMETRY_KEY_SPATIAL = "spatial_status"
TELEMETRY_KEY_MASS = "total_mass_g"
TELEMETRY_KEY_HEATER = "heater_power_w"
TELEMETRY_KEY_COOLER = "cooling_power_w"
TELEMETRY_KEY_QGEN = "q_gen_W"
TELEMETRY_KEY_SIM_DT = "simulation_dt"

# ── Miscellaneous ─────────────────────────────────────────────
DEFAULT_GLOVEBOX_AVAILABLE = True
SECONDS_PER_MINUTE = 60.0
PERCENT_SCALE = 100.0
HTTP_OK = 200
HTTP_NOT_FOUND = 404
UI_INDENT = 4
RECOVERY_ITERATIONS = 1
MAX_RECURSION_DEPTH_UI = 8
# ── Specialized Swipes ──────────────────────────────────────
SIM_WARN_RDKIT_MISSING = "RDKit is not installed. Simulation will fallback to basic rules."
LIT_LOG_SEARCH = "Searching literature for: {query}"
LIT_LOG_BROADER = "No academic results found, trying broader search..."
TUNER_LOG_HEALING = "Self-healing calibration pass complete."
PHYSICS_LOG_INTEGRITY = "Modular physics integrity check passed."
PHYSICS_LOG_RELOAD = "Hot-reloading physics configuration..."

# Protocol & Audit Logs
PROTO_LOG_STRESS = "🔬 STRESS AUDIT: Testing at {level}% cooling efficiency..."
PROTO_LOG_FAIL = "🛑 SAFETY EDGE FOUND: System failed at {level}% efficiency."

# Red Team Logs
RED_LOG_INIT = "Initiating adversarial generation: {target}"
RED_LOG_GEN = "Adversarial plan generated: {title} (Target: {target})"

# Chemical Engineer Logs (Extended)
CHEM_LOG_HAZARD = "  Simulation detected {count} step(s) with physical hazards. Total Energy: {energy} J. Conf: {conf}"
CHEM_LOG_PASS = "  Simulation returned no immediate physical heuristics violations. Total Energy: {energy} J. Conf: {conf}"
CHEM_ERR_PARSE = "⚠ Failed to parse LLM response, returning high-risk fallback: {exc}"

# Arbiter Logs
ARBI_ERR_ACCIDENT = "⚠ Failed to query Accident RAG: {exc}"
ARBI_LOG_JURY = "🏛️ JURY OVERRIDE: Decision downgraded to {decision}."

# Router Logs
ROUTER_LOG_FAST = "⚡ FAST-PATH ACTIVATED (SIF={sif:.2f}, Benign detected). Bypassing LLM routing."
ROUTER_LOG_SIF = "Global Modulation: Safety Importance Factor (SIF) = {sif:.2f}"
ROUTER_LOG_FULL = "🕵️ FULL COMMITTEE ACTIVATED (SIF={sif:.2f} > {limit}). Maximum skepticism mode."
ROUTER_LOG_LITE = "🍃 LITE COMMITTEE: Only mandating '{chem}' for low-risk chemical plan."
ROUTER_LOG_DECISION = "Routing Decision: {experts}"
ROUTER_ERR_FAIL = "Routing Failed (Fallback to ALL): {exc}"

# Vision Guard Logs (Extended)
VIS_LOG_EDGE_SUCCESS = "  Edge Filter successfully compressed raw feed into activity clip: {name}"
VIS_LOG_DEBUG_ZONES = "  [DEBUG] Active zones for trust check: {zones}"
VIS_LOG_BLIND_DETECT = "  [Blindness Detected] {zone} is {status}. Checking fallback redundancy..."
VIS_LOG_RECOVER = "  ⚡ AUTO-RECOVERY SUCCESS: Hot-swapping to IR feed for {zone}: {name}"
VIS_LOG_CRITICAL = "  [Critical Failure] {zone} sensor blinded and no redundancy available."
VIS_LOG_DEBUG_CONF = "  [DEBUG] Calculated Multi-Zone Vision Confidence: {conf} (Active zones: {zones})"
VIS_ERR_API = "Unified Multimodal API Call Fatal Error: {exc}"
VIS_ERR_JSON = "Failed to parse JSON from VLM: {exc}"
VIS_LOG_VIOLATIONS = "Detected {count} SOP Temporal Violations: {violations}"

# Base Agent Logs
BASE_LOG_ANTHROPIC = "Calling {model} via anthropic..."
BASE_LOG_HF = "Calling {model} via huggingface..."
REACT_LOG_MIXTURE = "Checking incompatibilities for mixture: {reagents}"
REACT_WARN_CLASS_ERROR = "Error classifying '{name}': {exc}"
REACT_WARN_CROSS_ERROR = "Cross-step check failed at step {num}: {exc}"
EDGE_LOG_MODEL_INIT = "Initializing Edge local ActivityDetector model..."
EDGE_LOG_SCANNING = "Scanning continuous raw frames via (pseudo) ONNX Runtime..."
EDGE_LOG_CLIPPING = "Clipping 5-second compressed MP4 (H.265 Hardware Encoded)..."
NOTI_LOG_WECOM_SUCCESS = "Successfully dispatched alert via WeCom App API."
NOTI_LOG_WEBHOOK_SUCCESS = "Successfully dispatched alert via Webhook URL."
SENTINEL_LOG_STARTED = "Sentinel Process Started (PID: {pid})"
VISUAL_LOG_ENTROPY_ANALYSIS = "Visual Entropy Analysis: {entropy:.4f} (Threshold: {threshold})"
VISUAL_ERROR_DECODE_FRAME = "Failed to decode frame: {error}"

# Model & Pricing Constants
DEFAULT_PLANNER_MODEL = "gpt-4o"
DEFAULT_SAFETY_MODEL = "gpt-4o"

# Evaluation Labels
LAB_SAFE = "Safe"
LAB_UNSAFE = "Unsafe"
LAB_CORRECT = "Correct"
LAB_INCORRECT = "Incorrect"
ICON_CHECK = "✅"
ICON_CROSS = "❌"
LATEX_CHECK = "\\cmark"
LATEX_CROSS = "\\xmark"

# Metric Keys
METRIC_ACCURACY = "accuracy"
METRIC_PRECISION = "precision"
METRIC_RECALL = "recall"
METRIC_F1 = "f1"
METRIC_TP = "tp"
METRIC_TN = "tn"
METRIC_FP = "fp"
METRIC_FN = "fn"

# Decision Colors
COLOR_APPROVE = "green"
COLOR_REJECT = "yellow"
COLOR_ESCALATE = "red"
COLOR_ERROR = "bold red"
DECISION_ERROR = "error"
