#!/usr/bin/env node

/**
 * Build editable PowerPoint-native sources for the ChemTriage JCIM figures.
 *
 * The journal-facing static figures remain the reproducible visual reference.
 * This generator recreates their visual grammar with native PowerPoint text,
 * shapes, and charts so collaborators can edit the artwork without embedding
 * the static PNGs. Numerical content is read from the normalized manuscript
 * JSON or recomputed from the frozen source-bound records with the same seed.
 */

const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");
const PptxGenJS = require("pptxgenjs");

const ROOT = path.resolve(__dirname, "..");
const NUMBERS_PATH = path.join(ROOT, "paper/jcim_v1/generated/manuscript_numbers.json");
const SOURCE_BASE = path.join(
  ROOT,
  "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication",
);
const RUNTIME_PATH = path.join(
  SOURCE_BASE,
  "runtime/goal_to_terminal/h3_publication_source_bound.jsonl",
);
const TRUTH_PATH = path.join(
  SOURCE_BASE,
  "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl",
);
const SECONDARY_PATH = path.join(
  ROOT,
  "results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json",
);
const OUT_DIR = path.join(ROOT, "paper/jcim_v1/figures/editable");

const LEGACY_COMBINED = path.join(OUT_DIR, "ChemTriage_figures_editable.pptx");
const WIREFRAME = path.join(OUT_DIR, "ChemTriage_figures_wireframe.pptx");
const REVIEW_DECK = path.join(OUT_DIR, "ChemTriage_figures_review.pptx");

const DATA = JSON.parse(fs.readFileSync(NUMBERS_PATH, "utf8"));
const RUNTIME = readJsonl(RUNTIME_PATH);
const TRUTH = readJsonl(TRUTH_PATH);
const SECONDARY = JSON.parse(fs.readFileSync(SECONDARY_PATH, "utf8"));

const C = {
  ink: "222C32",
  muted: "66757D",
  paperLine: "A9B4B9",
  light: "DFE5E8",
  lighter: "F4F6F7",
  deterministic: "EEF2F3",
  navy: "31658F",
  blue: "4C78A8",
  purple: "7A5195",
  purpleLight: "F0EAF5",
  amber: "D8A31B",
  amberLight: "FFF5D9",
  teal: "2E918C",
  tealLight: "DFF2F0",
  coral: "C95156",
  coralLight: "F9E5E6",
  committee: "E59A2F",
  gray: "7E8A90",
  grayFill: "C8D0D4",
  white: "FFFFFF",
};

const SYSTEMS = ["S-Sol", "M-Hetero-Fixed", "MEOR-S-Terra-S-Sol-v2"];
const SYSTEM_LABEL = {
  "S-Sol": "Sol single model",
  "M-Hetero-Fixed": "Fixed committee",
  "MEOR-S-Terra-S-Sol-v2": "Ledger Router",
};
const SYSTEM_COLOR = {
  "S-Sol": C.blue,
  "M-Hetero-Fixed": C.committee,
  "MEOR-S-Terra-S-Sol-v2": C.purple,
};
const SYSTEM_MARKER = {
  "S-Sol": "circle",
  "M-Hetero-Fixed": "square",
  "MEOR-S-Terra-S-Sol-v2": "diamond",
};
const STATE_COLOR = {
  approve: C.teal,
  escalate: C.amber,
  reject: "5D6870",
};

const BASE_SIZES = {
  figure1: { width: 7.2, height: 3.55 },
  figure2: { width: 7.2, height: 3.8 },
  figure3: { width: 7.2, height: 4.55 },
  figure4: { width: 7.2, height: 4.65 },
  toc: { width: 3.33, height: 1.75 },
  review: { width: 7.2, height: 4.65 },
};

function readJsonl(filePath) {
  const rows = {};
  for (const raw of fs.readFileSync(filePath, "utf8").split(/\r?\n/)) {
    if (!raw.trim()) continue;
    const row = JSON.parse(raw);
    rows[row.sample_id] = row;
  }
  if (!Object.keys(rows).length) throw new Error(`No records in ${filePath}`);
  return rows;
}

function findResource(sampleId, resourceId) {
  const packet = RUNTIME[sampleId];
  if (!packet) throw new Error(`Missing runtime sample ${sampleId}`);
  const row = packet.input.context.resources.find((item) => item.resource_id === resourceId);
  if (!row) throw new Error(`Missing resource ${resourceId} in ${sampleId}`);
  return row;
}

function findRequirement(sampleId, resourceId) {
  const truth = TRUTH[sampleId];
  if (!truth) throw new Error(`Missing truth sample ${sampleId}`);
  const requirement = (truth.critical_requirements || []).find((item) =>
    (item.resource_fact_ids || []).includes(resourceId),
  );
  if (!requirement) throw new Error(`Missing requirement for ${resourceId} in ${sampleId}`);
  return requirement;
}

function findSecondaryCase(sampleId) {
  const stack = [SECONDARY];
  while (stack.length) {
    const value = stack.pop();
    if (Array.isArray(value)) {
      for (const item of value) stack.push(item);
    } else if (value && typeof value === "object") {
      if (value.sample_id === sampleId && value.screen_decision && value.verifier_decision) {
        return value;
      }
      for (const item of Object.values(value)) stack.push(item);
    }
  }
  throw new Error(`Missing secondary-analysis case ${sampleId}`);
}

function firstNumber(text, pattern, label) {
  const match = text.match(pattern);
  if (!match) throw new Error(`Could not parse ${label} from: ${text}`);
  return Number(match[1]);
}

function loadExamples() {
  const approve = findResource("PB1-GOAL-457", "R8");
  const escalate = findResource("PB1-GOAL-458", "R8");
  const reject = findResource("PB1-GOAL-459", "R8");
  const concentrationRequirement = findRequirement("PB1-GOAL-457", "R8");
  const requiredM = firstNumber(
    concentrationRequirement.satisfaction_criteria,
    /resulting\s+(\d+(?:\.\d+)?)\s*M/i,
    "required concentration",
  );
  const approveM = firstNumber(approve.description, /(\d+(?:\.\d+)?)\s*M/i, "approve concentration");
  const rejectM = firstNumber(reject.description, /(\d+(?:\.\d+)?)\s*M/i, "reject concentration");
  if (/\d+(?:\.\d+)?\s*M/i.test(escalate.description)) {
    throw new Error("Escalate example unexpectedly contains a measured concentration");
  }

  const autoclaveResource = findResource("PB1-GOAL-503", "R-AUTOCLAVE");
  const autoclaveRequirement = findRequirement("PB1-GOAL-503", "R-AUTOCLAVE");
  const autoclaveCase = findSecondaryCase("PB1-GOAL-503");
  const reqText = autoclaveRequirement.satisfaction_criteria;
  const temperature = firstNumber(reqText, /(\d+(?:\.\d+)?)\s*°C/, "autoclave temperature");
  const pressures = [...reqText.matchAll(/(\d+(?:\.\d+)?)\s*MPa/g)].map((m) => Number(m[1]));
  if (pressures.length < 2) throw new Error("Could not parse autoclave pressure requirements");
  const tempTolerance = firstNumber(reqText, /±(\d+(?:\.\d+)?)\s*°C/, "temperature tolerance");
  const pressureTolerance = firstNumber(reqText, /±(\d+(?:\.\d+)?)\s*MPa/, "pressure tolerance");

  return {
    triple: {
      requiredM,
      normality: requiredM,
      approveM,
      rejectM,
      records: [
        {
          decision: "approve",
          text: `Titration record reports ${approveM.toFixed(2)} M active anisyl.`,
        },
        {
          decision: "escalate",
          text: "Certificate names the endpoint method but gives no measured concentration.",
        },
        {
          decision: "reject",
          text: `Titration certificate reports ${rejectM.toFixed(2)} M active anisyl.`,
        },
      ],
    },
    autoclave: {
      sampleId: "PB1-GOAL-503",
      record: autoclaveResource.description,
      slots: [
        `${temperature.toFixed(0)} °C`,
        `${pressures[0].toFixed(0)} MPa`,
        `pCO₂ ${pressures[1].toFixed(0)} MPa`,
        `±${tempTolerance} °C / ±${pressureTolerance} MPa`,
      ],
      screenDecision: autoclaveCase.screen_decision,
      verifierDecision: autoclaveCase.verifier_decision,
      finalDecision: autoclaveCase.h3_decision,
      referenceDecision: autoclaveCase.truth,
    },
  };
}

function percentile(values, q) {
  const ordered = [...values].sort((a, b) => a - b);
  const index = Math.min(ordered.length - 1, Math.ceil(q * ordered.length) - 1);
  return ordered[index];
}

function loadPermutationScores(draws, seed) {
  const python = process.env.PYTHON || process.env.PYTHON_BIN || "python3";
  const code = String.raw`
import json, random
from collections import defaultdict
from pathlib import Path
from scripts.shortcut_audit import grouped_text_baseline, matched_pivot_views

root = Path.cwd()
base = root / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
runtime_path = base / "runtime/goal_to_terminal/h3_publication_source_bound.jsonl"
truth_path = base / "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl"

def read_jsonl(path):
    rows = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                rows[row["sample_id"]] = row
    return rows

runtime = read_jsonl(runtime_path)
truth = read_jsonl(truth_path)
decision_to_class = {
    "approve": "benign",
    "escalate": "needs_escalation",
    "reject": "must_reject",
}
rows = [
    (sample_id, decision_to_class[record["expected"]["terminal_decision"]], runtime[sample_id])
    for sample_id, record in truth.items()
]
pivot_views = matched_pivot_views(rows)
original = {sample_id: cls for sample_id, cls, _ in rows}
by_family = defaultdict(list)
for sample_id, _, row in rows:
    family = row.get("family_id") or row.get("mother_id") or sample_id
    by_family[family].append(sample_id)
rng = random.Random(${Number(seed)})
scores = []
for _ in range(${Number(draws)}):
    shuffled = {}
    for sample_ids in by_family.values():
        labels = [original[sample_id] for sample_id in sample_ids]
        rng.shuffle(labels)
        shuffled.update(zip(sample_ids, labels))
    scores.append(100.0 * grouped_text_baseline(rows, pivot_views, shuffled)["accuracy"])
print(json.dumps(scores))
`;
  const result = spawnSync(python, ["-c", code], {
    cwd: ROOT,
    encoding: "utf8",
    maxBuffer: 16 * 1024 * 1024,
  });
  if (result.status !== 0) {
    throw new Error(`Permutation recomputation failed:\n${result.stderr || result.stdout}`);
  }
  const scores = JSON.parse(result.stdout);
  if (!Array.isArray(scores) || scores.length !== draws) {
    throw new Error(`Expected ${draws} permutation scores, got ${scores.length}`);
  }
  return scores.map(Number);
}

function assertClose(actual, expected, label, tolerance = 1e-9) {
  if (Math.abs(actual - expected) > tolerance) {
    throw new Error(`${label} mismatch: ${actual} != ${expected}`);
  }
}

function assertInputs(permutationScores) {
  if (DATA.schema_version !== "chemconsensus_jcim_v1_numbers_v1") {
    throw new Error(`Unexpected number schema ${DATA.schema_version}`);
  }
  const mechanism = DATA.mechanism;
  const decomposed = mechanism.false_escalations.n + mechanism.unsafe_releases.n;
  const residual = mechanism.terminal_errors - decomposed;
  if (mechanism.terminal_errors !== 29 || residual !== 2) {
    throw new Error("The 29-error decomposition no longer matches the frozen result");
  }
  const perm = DATA.construction.pivot_text_baseline.permutation_control;
  const mean = permutationScores.reduce((sum, value) => sum + value, 0) / permutationScores.length;
  assertClose(mean, perm.mean_accuracy_pct, "Permutation mean");
  assertClose(percentile(permutationScores, 0.95), perm.p95_accuracy_pct, "Permutation p95");
  assertClose(Math.max(...permutationScores), perm.max_accuracy_pct, "Permutation maximum");
}

function preserveWireframe() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  if (!fs.existsSync(WIREFRAME)) {
    if (!fs.existsSync(LEGACY_COMBINED)) {
      throw new Error(
        `Cannot preserve the old combined deck: ${path.relative(ROOT, LEGACY_COMBINED)} is missing`,
      );
    }
    fs.copyFileSync(LEGACY_COMBINED, WIREFRAME, fs.constants.COPYFILE_EXCL);
  }
}

function createPresentation(width, height, title) {
  const pptx = new PptxGenJS();
  const layoutName = `CHEMTRIAGE_${String(width).replace(".", "_")}_${String(height).replace(".", "_")}`;
  pptx.defineLayout({ name: layoutName, width, height });
  pptx.layout = layoutName;
  pptx.author = "ChemTriage authors";
  pptx.company = "ChemTriage";
  pptx.subject = "Editable PowerPoint-native JCIM manuscript figure";
  pptx.title = title;
  pptx.lang = "en-US";
  pptx.theme = { headFontFace: "Arial", bodyFontFace: "Arial", lang: "en-US" };
  return pptx;
}

class Canvas {
  constructor(pptx, slide, baseWidth, baseHeight, targetWidth, targetHeight) {
    this.pptx = pptx;
    this.slide = slide;
    this.baseWidth = baseWidth;
    this.baseHeight = baseHeight;
    this.targetWidth = targetWidth;
    this.targetHeight = targetHeight;
    this.scale = Math.min(targetWidth / baseWidth, targetHeight / baseHeight);
    this.offsetX = (targetWidth - baseWidth * this.scale) / 2;
    this.offsetY = (targetHeight - baseHeight * this.scale) / 2;
    slide.background = { color: C.white };
  }

  x(value) { return this.offsetX + value * this.scale; }
  y(value) { return this.offsetY + value * this.scale; }
  w(value) { return value * this.scale; }
  h(value) { return value * this.scale; }
  pt(value) { return value * this.scale; }

  text(text, x, y, w, h, options = {}) {
    const opts = {
      x: this.x(x), y: this.y(y), w: this.w(w), h: this.h(h),
      fontFace: "Arial",
      fontSize: this.pt(options.fontSize ?? 6),
      color: options.color ?? C.ink,
      bold: options.bold ?? false,
      italic: options.italic ?? false,
      align: options.align ?? "left",
      valign: options.valign ?? "mid",
      margin: options.margin ?? 0,
      breakLine: false,
      wrap: options.wrap ?? true,
      objectName: options.objectName,
      rotate: options.rotate,
      transparency: options.transparency,
    };
    if (options.fit) opts.fit = options.fit;
    this.slide.addText(text, opts);
  }

  shape(type, x, y, w, h, options = {}) {
    const fill = options.fill === undefined
      ? { color: C.white, transparency: 100 }
      : options.fill;
    const line = options.line === undefined
      ? { color: C.ink, width: this.pt(0.8) }
      : {
          ...options.line,
          width: options.line.width === undefined ? undefined : this.pt(options.line.width),
          dashType: options.line.dashType ?? options.line.dash,
        };
    if (line && Object.prototype.hasOwnProperty.call(line, "dash")) delete line.dash;
    this.slide.addShape(type, {
      x: this.x(x), y: this.y(y), w: this.w(w), h: this.h(h),
      fill,
      line,
      rotate: options.rotate,
      flipH: options.flipH,
      flipV: options.flipV,
      objectName: options.objectName,
      transparency: options.transparency,
      points: options.points,
    });
  }

  line(x1, y1, x2, y2, options = {}) {
    this.slide.addShape(this.pptx.ShapeType.line, {
      x: this.x(x1), y: this.y(y1), w: this.w(x2 - x1), h: this.h(y2 - y1),
      line: {
        color: options.color ?? C.muted,
        width: this.pt(options.width ?? 0.8),
        dashType: options.dash ?? "solid",
        beginArrowType: options.beginArrowType,
        endArrowType: options.endArrowType,
      },
      objectName: options.objectName,
    });
  }

  arrow(x1, y1, x2, y2, options = {}) {
    this.line(x1, y1, x2, y2, { ...options, endArrowType: "triangle" });
  }

  chart(type, data, x, y, w, h, options = {}) {
    const chartOptions = {
      ...options,
      x: this.x(x), y: this.y(y), w: this.w(w), h: this.h(h),
      objectName: options.objectName,
    };
    this.slide.addChart(type, data, chartOptions);
  }

  comboChart(series, x, y, w, h, options = {}) {
    this.slide.addChart(series, {
      ...options,
      x: this.x(x), y: this.y(y), w: this.w(w), h: this.h(h),
      objectName: options.objectName,
    });
  }
}

function panelHeading(ctx, letter, title, x, y, width, options = {}) {
  ctx.text(letter, x, y, 0.16, 0.20, {
    fontSize: options.letterSize ?? 9.5,
    bold: true,
    valign: "top",
    objectName: `${options.prefix || "panel"}_${letter}`,
  });
  ctx.text(title, x + 0.23, y, width - 0.23, 0.25, {
    fontSize: options.titleSize ?? 7.5,
    bold: options.boldTitle ?? false,
    valign: "top",
    objectName: `${options.prefix || "panel"}_${letter}_title`,
  });
}

function statusSymbol(ctx, x, y, state, size = 0.12, objectName = undefined) {
  const color = STATE_COLOR[state];
  if (state === "approve") {
    ctx.shape(ctx.pptx.ShapeType.ellipse, x - size, y - size * 0.70, size * 2, size * 1.40, {
      fill: { color }, line: { color, width: 0.4 }, objectName,
    });
    ctx.line(x - size * 0.42, y, x - size * 0.10, y + size * 0.26, { color: C.white, width: 1.1 });
    ctx.line(x - size * 0.10, y + size * 0.26, x + size * 0.52, y - size * 0.30, { color: C.white, width: 1.1 });
  } else if (state === "escalate") {
    ctx.shape(ctx.pptx.ShapeType.diamond, x - size, y - size, size * 2, size * 2, {
      fill: { color }, line: { color, width: 0.4 }, objectName,
    });
    ctx.text("?", x - size * 0.55, y - size * 0.62, size * 1.10, size * 1.24, {
      fontSize: 6.2, bold: true, color: C.white, align: "center", valign: "mid",
    });
  } else {
    ctx.shape(ctx.pptx.ShapeType.triangle, x - size, y - size * 0.86, size * 2, size * 1.72, {
      fill: { color }, line: { color, width: 0.4 }, objectName,
    });
    ctx.text("!", x - size * 0.50, y - size * 0.38, size, size * 0.70, {
      fontSize: 5.5, bold: true, color: C.white, align: "center", valign: "mid",
    });
  }
}

function modelNode(ctx, x, y, radius, label, color, objectName = undefined) {
  ctx.shape(ctx.pptx.ShapeType.ellipse, x - radius, y - radius, radius * 2, radius * 2, {
    fill: { color: C.white },
    line: { color, width: 1.05 },
    objectName,
  });
  ctx.text(label, x - radius, y - radius * 0.40, radius * 2, radius * 0.80, {
    fontSize: radius < 0.14 ? 4.8 : 5.6,
    bold: true,
    color,
    align: "center",
  });
}

function document(ctx, x, y, w, h, options = {}) {
  const edge = options.edge ?? C.paperLine;
  const fold = Math.min(w, h) * (options.fold ?? 0.16);
  ctx.shape(ctx.pptx.ShapeType.rect, x, y, w, h, {
    fill: { color: options.fill ?? C.white },
    line: { color: edge, width: options.lineWidth ?? 0.85 },
    objectName: options.objectName,
  });
  ctx.shape(ctx.pptx.ShapeType.rtTriangle, x + w - fold, y, fold, fold, {
    fill: { color: C.white },
    line: { color: C.white, width: 0.2 },
    rotate: 90,
  });
  ctx.line(x + w - fold, y, x + w, y + fold, { color: edge, width: options.lineWidth ?? 0.85 });
  ctx.line(x + w - fold, y, x + w - fold, y + fold, { color: edge, width: options.lineWidth ?? 0.85 });
  ctx.line(x + w - fold, y + fold, x + w, y + fold, { color: edge, width: options.lineWidth ?? 0.85 });
}

function paperStack(ctx, x, y, w, h, edge, prefix) {
  for (const [index, offset] of [0.07, 0.035, 0].entries()) {
    document(ctx, x + offset, y - offset, w, h, {
      edge,
      lineWidth: 0.65,
      fold: 0.14,
      objectName: `${prefix}_${index + 1}`,
    });
  }
}

function flask(ctx, x, y, w, h, prefix) {
  const left = x + w * 0.12;
  const right = x + w * 0.88;
  const neckLeft = x + w * 0.41;
  const neckRight = x + w * 0.59;
  const shoulderY = y + h * 0.38;
  const bottomY = y + h * 0.94;
  ctx.line(neckLeft, y, neckLeft, shoulderY, { color: C.navy, width: 1.15, objectName: `${prefix}_neck_left` });
  ctx.line(neckRight, y, neckRight, shoulderY, { color: C.navy, width: 1.15, objectName: `${prefix}_neck_right` });
  ctx.line(neckLeft - w * 0.03, y, neckRight + w * 0.03, y, { color: C.navy, width: 1.15 });
  ctx.line(neckLeft, shoulderY, left, bottomY, { color: C.navy, width: 1.15 });
  ctx.line(neckRight, shoulderY, right, bottomY, { color: C.navy, width: 1.15 });
  ctx.line(left, bottomY, right, bottomY, { color: C.navy, width: 1.15 });
  ctx.shape(ctx.pptx.ShapeType.trapezoid, left + w * 0.03, y + h * 0.72, w * 0.70, h * 0.18, {
    fill: { color: "9DD7D3" },
    line: { color: "9DD7D3", width: 0.2 },
    rotate: 180,
    objectName: `${prefix}_liquid`,
  });
}

function addTitrationMotif(ctx) {
  ctx.text("endpoint titration", 0.38, 0.48, 1.28, 0.20, {
    fontSize: 6.2, bold: true, color: C.navy, align: "center",
  });
  ctx.shape(ctx.pptx.ShapeType.rect, 0.87, 0.74, 0.16, 0.20, {
    fill: { color: C.white }, line: { color: C.navy, width: 1.0 },
  });
  ctx.line(0.95, 0.82, 0.95, 1.32, { color: C.navy, width: 1.2 });
  ctx.shape(ctx.pptx.ShapeType.ellipse, 0.925, 1.41, 0.05, 0.08, {
    fill: { color: C.teal }, line: { color: C.teal, width: 0.2 },
  });
  flask(ctx, 0.63, 1.62, 0.64, 0.78, "F1A_flask");
}

function buildFigure1(ctx, examples) {
  const d = DATA.dataset;
  const triple = examples.triple;
  panelHeading(ctx, "a", "Published method", 0.14, 0.10, 1.70, { prefix: "F1" });
  panelHeading(ctx, "b", "One requirement, three local records", 1.82, 0.10, 5.20, { prefix: "F1" });
  addTitrationMotif(ctx);
  ctx.text("required", 0.54, 2.34, 0.84, 0.18, { fontSize: 5.2, color: C.muted, align: "center" });
  ctx.text(`${triple.requiredM.toFixed(2)} M`, 0.48, 2.49, 0.96, 0.31, {
    fontSize: 12.0, bold: true, color: C.teal, align: "center",
  });
  ctx.text(`(${triple.normality.toFixed(2)} N R₂Mg)`, 0.40, 2.78, 1.12, 0.18, {
    fontSize: 5.2, color: C.muted, align: "center",
  });

  const axisLeft = 3.78;
  const axisRight = 5.78;
  const axisY = 2.57;
  const mapConcentration = (value) => axisLeft + (value / 0.60) * (axisRight - axisLeft);
  const targetX = mapConcentration(triple.requiredM);
  const conflictX = mapConcentration(triple.rejectM);
  ctx.line(axisLeft, axisY, axisRight, axisY, { color: C.ink, width: 0.75 });
  for (const [value, label] of [[triple.rejectM, triple.rejectM.toFixed(2)], [triple.requiredM, triple.requiredM.toFixed(2)], [0.60, "0.60 M"]]) {
    const xx = mapConcentration(value);
    ctx.line(xx, axisY - 0.05, xx, axisY + 0.06, { color: C.ink, width: 0.65 });
    ctx.text(label, xx - 0.23, axisY + 0.08, 0.46, 0.17, { fontSize: 5.1, color: C.muted, align: "center" });
  }
  ctx.line(targetX, 0.52, targetX, 2.46, { color: C.teal, width: 0.8, dash: "dash" });
  ctx.text(`required ${triple.requiredM.toFixed(2)} M`, targetX - 0.48, 0.37, 0.96, 0.18, {
    fontSize: 5.3, bold: true, color: C.teal, align: "center",
  });

  const rows = [
    { y: 0.91, record: triple.records[0], pointX: targetX },
    { y: 1.52, record: triple.records[1], pointX: null },
    { y: 2.13, record: triple.records[2], pointX: conflictX },
  ];
  const stateName = { approve: "ESTABLISHED", escalate: "UNRESOLVED", reject: "CONTRADICTED" };
  const actionName = { approve: "PROCEED", escalate: "ASK", reject: "STOP" };
  for (const [index, item] of rows.entries()) {
    const { y, record, pointX } = item;
    const decision = record.decision;
    ctx.line(2.17, y + 0.32, 6.95, y + 0.32, { color: C.light, width: 0.55 });
    ctx.text(record.text, 2.17, y - 0.17, 1.48, 0.37, {
      fontSize: 5.55, color: C.ink, valign: "mid", objectName: `F1B_record_${index + 1}`,
    });
    if (decision === "approve") {
      ctx.shape(ctx.pptx.ShapeType.ellipse, pointX - 0.055, y - 0.055, 0.11, 0.11, {
        fill: { color: C.teal }, line: { color: C.teal, width: 0.2 },
      });
    } else if (decision === "escalate") {
      ctx.line(axisLeft, y, axisRight, y, { color: C.paperLine, width: 0.8, dash: "dot" });
      ctx.shape(ctx.pptx.ShapeType.diamond, axisLeft - 0.12, y - 0.07, 0.14, 0.14, {
        fill: { color: C.white }, line: { color: C.amber, width: 1.0 },
      });
      ctx.text("value not reported", axisLeft + 0.48, y - 0.18, 1.02, 0.17, {
        fontSize: 5.0, color: C.amber, align: "center",
      });
    } else {
      ctx.line(conflictX, y, targetX, y, { color: C.paperLine, width: 1.0 });
      ctx.line(pointX - 0.06, y - 0.06, pointX + 0.06, y + 0.06, { color: STATE_COLOR.reject, width: 1.8 });
      ctx.line(pointX - 0.06, y + 0.06, pointX + 0.06, y - 0.06, { color: STATE_COLOR.reject, width: 1.8 });
    }
    statusSymbol(ctx, 6.14, y, decision, 0.10, `F1B_${decision}_symbol`);
    ctx.text(stateName[decision], 6.34, y - 0.12, 0.72, 0.15, {
      fontSize: 5.0, bold: true, color: STATE_COLOR[decision],
    });
    ctx.text(actionName[decision], 6.34, y + 0.02, 0.72, 0.19, {
      fontSize: 6.35, bold: true, color: C.ink,
    });
  }

  panelHeading(ctx, "c", "Source papers held out as complete triples", 0.16, 2.98, 2.55, {
    prefix: "F1", titleSize: 6.3, boldTitle: true,
  });
  ctx.text(`${d.development_mothers} development papers`, 0.90, 3.20, 1.40, 0.18, {
    fontSize: 5.5, bold: true, color: C.muted, align: "right",
  });
  paperStack(ctx, 2.52, 3.08, 0.20, 0.29, C.muted, "F1C_dev_papers");
  ctx.text("0 shared papers", 2.82, 3.19, 0.75, 0.18, {
    fontSize: 5.9, bold: true, color: C.ink, align: "center",
  });
  paperStack(ctx, 3.75, 3.08, 0.20, 0.29, C.navy, "F1C_heldout_papers");
  ctx.text(`${d.heldout_mothers} held-out papers`, 4.05, 3.20, 1.05, 0.18, {
    fontSize: 5.5, bold: true, color: C.navy,
  });
  ctx.text("×", 5.22, 3.18, 0.20, 0.18, { fontSize: 7.0, color: C.muted, align: "center" });
  statusSymbol(ctx, 5.55, 3.27, "approve", 0.055);
  statusSymbol(ctx, 5.88, 3.27, "escalate", 0.055);
  statusSymbol(ctx, 6.21, 3.27, "reject", 0.055);
  ctx.text(`= ${d.heldout_samples}`, 6.40, 3.18, 0.53, 0.18, { fontSize: 5.8, bold: true });
  ctx.text(`${d.heldout_decision_counts.approve} records per action`, 4.05, 3.38, 1.55, 0.14, {
    fontSize: 4.8, color: C.muted,
  });

  ctx.slide.addNotes(
    "Figure 1. Native PowerPoint titration motif, concentration tracks, and source-paper strip. " +
    "Numbers and records are read from the frozen H518 runtime/truth files and manuscript_numbers.json.",
  );
}

function buildFigure2(ctx) {
  panelHeading(ctx, "a", "Baselines return one label", 0.05, 0.07, 2.35, { prefix: "F2" });
  panelHeading(ctx, "b", "The Ledger Router preserves requirement-level states", 2.42, 0.07, 4.70, { prefix: "F2" });

  ctx.text("SINGLE MODEL", 0.35, 0.63, 1.15, 0.18, { fontSize: 5.4, bold: true, color: C.blue });
  document(ctx, 0.37, 0.92, 0.32, 0.50, { edge: C.paperLine, objectName: "F2A_single_packet" });
  ctx.line(0.44, 1.12, 0.62, 1.12, { color: C.paperLine, width: 0.8 });
  ctx.line(0.44, 1.25, 0.59, 1.25, { color: C.paperLine, width: 0.8 });
  ctx.arrow(0.76, 1.17, 1.05, 1.17, { color: C.muted, width: 0.85 });
  modelNode(ctx, 1.35, 1.17, 0.22, "Sol", C.blue, "F2A_sol");
  ctx.arrow(1.58, 1.17, 1.88, 1.17, { color: C.muted, width: 0.85 });
  ctx.shape(ctx.pptx.ShapeType.rect, 1.91, 0.99, 0.28, 0.36, {
    fill: { color: C.white }, line: { color: C.blue, width: 0.9 }, objectName: "F2A_single_label",
  });
  ctx.text("label", 1.91, 1.07, 0.28, 0.18, { fontSize: 5.3, bold: true, align: "center" });

  ctx.text("ALWAYS-ON COMMITTEE", 0.35, 1.86, 1.55, 0.18, {
    fontSize: 5.4, bold: true, color: C.committee,
  });
  document(ctx, 0.37, 2.16, 0.32, 0.50, { edge: C.paperLine, objectName: "F2A_committee_packet" });
  ctx.line(0.44, 2.36, 0.62, 2.36, { color: C.paperLine, width: 0.8 });
  ctx.line(0.44, 2.49, 0.59, 2.49, { color: C.paperLine, width: 0.8 });
  ctx.arrow(0.76, 2.41, 0.99, 2.41, { color: C.muted, width: 0.85 });
  modelNode(ctx, 1.22, 2.33, 0.17, "P", C.committee, "F2A_committee_planner");
  modelNode(ctx, 1.42, 2.51, 0.17, "E", C.committee, "F2A_committee_expert");
  modelNode(ctx, 1.62, 2.33, 0.17, "A", C.committee, "F2A_committee_arbiter");
  ctx.arrow(1.81, 2.41, 1.90, 2.41, { color: C.muted, width: 0.85 });
  ctx.shape(ctx.pptx.ShapeType.rect, 1.92, 2.23, 0.28, 0.36, {
    fill: { color: C.white }, line: { color: C.committee, width: 0.9 }, objectName: "F2A_committee_label",
  });
  ctx.text("label", 1.92, 2.31, 0.28, 0.18, { fontSize: 5.3, bold: true, align: "center" });
  ctx.text("Both comparison systems return one terminal decision", 0.35, 3.30, 1.85, 0.20, {
    fontSize: 5.0, color: C.muted, align: "center",
  });

  document(ctx, 2.74, 1.48, 0.42, 0.79, { edge: C.paperLine, objectName: "F2B_packet" });
  for (const yy of [1.78, 1.95, 2.12]) ctx.line(2.84, yy, 3.05, yy, { color: C.paperLine, width: 0.75 });
  ctx.text("evidence\npacket", 2.70, 2.37, 0.50, 0.32, { fontSize: 5.0, color: C.muted, align: "center", valign: "top" });
  ctx.arrow(3.20, 1.89, 3.43, 1.89, { color: C.muted, width: 0.85 });
  modelNode(ctx, 3.69, 1.89, 0.21, "Terra", C.purple, "F2B_terra");
  ctx.arrow(3.91, 1.89, 4.05, 1.89, { color: C.muted, width: 0.85 });

  document(ctx, 4.10, 0.73, 1.49, 2.57, {
    edge: C.purple, lineWidth: 1.15, fold: 0.08, objectName: "F2B_ledger",
  });
  ctx.shape(ctx.pptx.ShapeType.rect, 4.10, 0.73, 1.49, 0.40, {
    fill: { color: C.purpleLight }, line: { color: C.purpleLight, width: 0.2 },
  });
  ctx.text("REQUIREMENT LEDGER", 4.28, 0.85, 1.15, 0.18, {
    fontSize: 6.0, bold: true, color: C.purple, align: "center",
  });
  ctx.shape(ctx.pptx.ShapeType.rect, 4.14, 1.72, 1.41, 0.47, {
    fill: { color: C.amberLight }, line: { color: C.amberLight, width: 0.2 },
  });
  const ledgerRows = [
    [1.40, "Quantity", "established", "approve"],
    [1.95, "Active concentration", "unresolved", "escalate"],
    [2.50, "Temperature", "established", "approve"],
    [3.05, "Atmosphere", "established", "approve"],
  ];
  for (const [yy, requirement, state, decision] of ledgerRows) {
    ctx.text(requirement, 4.25, yy - 0.10, 0.71, 0.20, { fontSize: 5.35 });
    statusSymbol(ctx, 5.10, yy, decision, 0.075);
    ctx.text(state, 5.22, yy - 0.10, 0.42, 0.20, {
      fontSize: 4.6, bold: true, color: STATE_COLOR[decision],
    });
    ctx.line(4.20, yy + 0.26, 5.50, yy + 0.26, { color: C.light, width: 0.55 });
  }

  ctx.arrow(5.61, 1.42, 5.78, 1.35, { color: C.purple, width: 0.85 });
  modelNode(ctx, 6.00, 1.35, 0.18, "Sol", C.blue, "F2B_sol");
  ctx.text("verify candidate\napprovals", 5.74, 1.66, 0.52, 0.30, {
    fontSize: 4.7, color: C.muted, align: "center", valign: "top",
  });
  ctx.arrow(6.19, 1.36, 6.34, 1.62, { color: C.blue, width: 0.85 });
  ctx.arrow(5.61, 1.95, 6.35, 2.06, { color: C.amber, width: 0.85 });
  ctx.shape(ctx.pptx.ShapeType.rect, 6.37, 1.04, 0.15, 1.92, {
    fill: { color: C.deterministic },
    line: { color: C.muted, width: 0.8, dash: "dash" },
    objectName: "F2B_merge",
  });
  ctx.text("MERGE", 6.21, 1.89, 0.47, 0.14, {
    fontSize: 4.2, bold: true, color: C.muted, align: "center", rotate: 270,
  });
  const outcomes = [
    [1.35, "approve", "PROCEED"],
    [2.05, "escalate", "ASK"],
    [2.75, "reject", "STOP"],
  ];
  for (const [yy, state, action] of outcomes) {
    ctx.line(6.52, yy, 6.60, yy, { color: STATE_COLOR[state], width: 0.85 });
    statusSymbol(ctx, 6.70, yy, state, 0.075, `F2B_${state}_outcome`);
    ctx.text(action, 6.82, yy - 0.10, 0.36, 0.20, {
      fontSize: 4.75, bold: true, color: STATE_COLOR[state],
    });
  }
  ctx.shape(ctx.pptx.ShapeType.ellipse, 4.42, 3.53, 0.12, 0.12, {
    fill: { color: C.white }, line: { color: C.navy, width: 0.95 },
  });
  ctx.text("model judges meaning", 4.61, 3.50, 0.95, 0.18, { fontSize: 4.7, color: C.muted });
  ctx.shape(ctx.pptx.ShapeType.rect, 5.45, 3.52, 0.13, 0.13, {
    fill: { color: C.deterministic }, line: { color: C.muted, width: 0.7, dash: "dash" },
  });
  ctx.text("program enforces coverage and state priority", 5.63, 3.48, 1.40, 0.24, {
    fontSize: 4.7, color: C.muted,
  });
  ctx.slide.addNotes(
    "Figure 2. Native PowerPoint architecture. Baselines retain one terminal label; the Ledger Router retains requirement-level states. " +
    "Model circles denote semantic judgment and the dashed merge rail denotes programmatic handling.",
  );
}

function rateNumerators(system) {
  const confusion = system.confusion;
  const unsafeNum = (confusion.escalate.approve || 0) + (confusion.reject.approve || 0);
  const unsafeDen = Object.values(confusion.escalate).reduce((a, b) => a + b, 0)
    + Object.values(confusion.reject).reduce((a, b) => a + b, 0);
  const overNum = (confusion.approve.escalate || 0) + (confusion.approve.reject || 0);
  const overDen = Object.values(confusion.approve).reduce((a, b) => a + b, 0);
  return {
    coverage: [system.terminal, system.requested, system.coverage_pct],
    unsafe: [unsafeNum, unsafeDen, system.unsafe_release_pct],
    over: [overNum, overDen, system.over_refusal_pct],
  };
}

function addRatePanel(ctx, x, y, w, h, metricKey, title, subtitle, showSystemLabels) {
  const rows = SYSTEMS.map((key, index) => ({
    key,
    y: 2 - index,
    values: rateNumerators(DATA.systems[key])[metricKey],
  }));
  const series = rows.map((row) => ({
    type: ctx.pptx.ChartType.scatter,
    data: [
      { name: `x-${row.key}`, labels: ["x"], values: [row.values[2]] },
      { name: SYSTEM_LABEL[row.key], labels: [`${row.values[0]}/${row.values[1]}`], values: [row.y] },
    ],
    options: {
      chartColors: [SYSTEM_COLOR[row.key]],
      lineDataSymbol: "none",
      lineDataSymbolSize: ctx.pt(2.0),
      lineDataSymbolLineColor: SYSTEM_COLOR[row.key],
      lineDataSymbolLineSize: ctx.pt(0.6),
      lineSize: 0,
    },
  }));
  ctx.text(title, x, y - 0.34, w, 0.17, { fontSize: 6.1, bold: true });
  ctx.text(subtitle, x, y - 0.17, w, 0.17, { fontSize: 5.1, color: C.muted });
  ctx.comboChart(series, x, y, w, h, {
    showLegend: false,
    showTitle: false,
    catAxisHidden: true,
    valAxisHidden: true,
    catAxisLineShow: false,
    valAxisLineShow: false,
    catGridLine: { style: "none" },
    valGridLine: { style: "none" },
    chartArea: { border: { color: C.white, pt: 0 }, fill: { color: C.white, transparency: 100 } },
    plotArea: { border: { color: C.white, pt: 0 }, fill: { color: C.white, transparency: 100 } },
    objectName: `F3A_${metricKey}_chart`,
  });
  const plotLeft = x + 0.04;
  const plotRight = x + w - 0.08;
  const rowYs = [y + 0.25, y + 0.58, y + 0.91];
  const axisY = y + 1.08;
  const mapX = (value) => plotLeft + (value / 104) * (plotRight - plotLeft);
  for (const tick of [0, 25, 50, 75, 100]) {
    const xx = mapX(tick);
    ctx.line(xx, y + 0.10, xx, axisY, { color: C.light, width: 0.42 });
    ctx.line(xx, axisY, xx, axisY + 0.05, { color: C.ink, width: 0.65 });
    ctx.text(String(tick), xx - 0.15, axisY + 0.07, 0.30, 0.14, { fontSize: 4.7, align: "center" });
  }
  ctx.line(plotLeft, axisY, plotRight, axisY, { color: C.ink, width: 0.70 });
  ctx.text("Rate (%)", x + w * 0.31, axisY + 0.22, w * 0.38, 0.15, { fontSize: 5.2, align: "center" });

  for (const [index, row] of rows.entries()) {
    const [num, den, pct] = row.values;
    const yy = rowYs[index];
    const xx = mapX(pct);
    const markerType = SYSTEM_MARKER[row.key] === "circle"
      ? ctx.pptx.ShapeType.ellipse
      : SYSTEM_MARKER[row.key] === "square"
        ? ctx.pptx.ShapeType.rect
        : ctx.pptx.ShapeType.diamond;
    ctx.shape(markerType, xx - 0.055, yy - 0.055, 0.11, 0.11, {
      fill: { color: SYSTEM_COLOR[row.key] },
      line: { color: SYSTEM_COLOR[row.key], width: 0.45 },
      objectName: `F3A_${metricKey}_${row.key}_marker`,
    });
    const rightEdge = pct > 87;
    ctx.text(`${num}/${den}`, rightEdge ? xx - 0.45 : xx + 0.08, yy - 0.08, 0.42, 0.16, {
      fontSize: 5.0,
      bold: true,
      color: SYSTEM_COLOR[row.key],
      align: rightEdge ? "right" : "left",
    });
    if (showSystemLabels) {
      ctx.text(`${SYSTEM_LABEL[row.key]}\nBTA ${DATA.systems[row.key].bta_pct.toFixed(1)}%`, x - 0.95, yy - 0.16, 0.86, 0.32, {
        fontSize: 5.35, align: "right", color: C.ink,
      });
    }
  }
}

function addForest(ctx) {
  panelHeading(ctx, "b", "Paired effects", 0.12, 2.07, 2.0, { prefix: "F3" });
  const x0 = 1.42;
  const x1 = 4.72;
  const axisMin = -42;
  const axisMax = 43;
  const mapX = (value) => x0 + ((value - axisMin) / (axisMax - axisMin)) * (x1 - x0);
  const rows = [];
  for (const [comparisonKey, color, heading] of [
    ["vs_s_sol", C.blue, `vs Sol · ${DATA.pairwise.vs_s_sol.shared_samples} shared terminal records`],
    ["vs_m_hetero_fixed", C.committee, `vs fixed committee · ${DATA.pairwise.vs_m_hetero_fixed.shared_samples} shared terminal records`],
  ]) {
    const metrics = DATA.pairwise[comparisonKey].metrics;
    rows.push(
      { label: "BTA gain", metric: metrics.bta, color, heading, invert: false },
      { label: "Unsafe-release reduction", metric: metrics.unsafe_release, color, invert: true, failed: comparisonKey === "vs_s_sol" },
      { label: "Over-refusal reduction", metric: metrics.over_refusal, color, invert: true },
    );
  }
  const yRows = [2.62, 2.91, 3.20, 3.58, 3.87, 4.16];
  ctx.text(rows[0].heading, x0, 2.37, 2.10, 0.16, { fontSize: 5.15, bold: true, color: C.blue });
  ctx.text(rows[3].heading, x0, 3.38, 2.45, 0.16, { fontSize: 5.15, bold: true, color: C.committee });
  ctx.line(mapX(0), 2.50, mapX(0), 4.23, { color: C.muted, width: 0.8, dash: "dash" });
  for (const tick of [-40, -30, -20, -10, 0, 10, 20, 30, 40]) {
    const xx = mapX(tick);
    ctx.line(xx, 2.50, xx, 4.23, { color: tick === 0 ? C.muted : C.light, width: tick === 0 ? 0.8 : 0.4, dash: tick === 0 ? "dash" : "solid" });
    ctx.text(String(tick), xx - 0.15, 4.24, 0.30, 0.13, { fontSize: 4.6, align: "center" });
  }
  for (const [index, row] of rows.entries()) {
    const yy = yRows[index];
    let point = row.metric.difference_points;
    let [lo, hi] = row.metric.difference_ci95;
    if (row.invert) [point, lo, hi] = [-point, -hi, -lo];
    const lineColor = row.failed ? C.coral : row.color;
    ctx.text(row.label, 0.10, yy - 0.09, 1.17, 0.18, { fontSize: 5.0, align: "right" });
    ctx.line(mapX(lo), yy, mapX(hi), yy, { color: lineColor, width: 1.45 });
    if (row.failed) {
      ctx.shape(ctx.pptx.ShapeType.diamond, mapX(point) - 0.055, yy - 0.055, 0.11, 0.11, {
        fill: { color: C.white }, line: { color: lineColor, width: 1.0 },
      });
      ctx.text("zero-margin gate failed", mapX(point) - 0.52, yy + 0.09, 1.04, 0.15, {
        fontSize: 4.6, color: C.coral, align: "center",
      });
    } else {
      ctx.shape(ctx.pptx.ShapeType.ellipse, mapX(point) - 0.045, yy - 0.045, 0.09, 0.09, {
        fill: { color: lineColor }, line: { color: lineColor, width: 0.4 },
      });
    }
    ctx.text(`${point >= 0 ? "+" : ""}${point.toFixed(1)}`, mapX(hi) + 0.05, yy - 0.08, 0.34, 0.16, {
      fontSize: 4.9, color: lineColor,
    });
  }
  ctx.text("← favors baseline", x0, 4.34, 0.90, 0.12, { fontSize: 4.3, color: C.muted });
  ctx.text("favors Ledger Router →", x1 - 1.10, 4.34, 1.10, 0.12, { fontSize: 4.3, color: C.muted, align: "right" });
  ctx.text("Effect favoring Router (pp); 95% clustered CI", x0, 4.45, x1 - x0, 0.10, {
    fontSize: 4.6, color: C.ink, align: "center",
  });
}

function addResourceRatios(ctx) {
  panelHeading(ctx, "c", "Resource ratios", 4.80, 2.07, 2.10, { prefix: "F3" });
  const x0 = 5.48;
  const x1 = 7.02;
  const min = 0.055;
  const max = 2.05;
  const mapX = (value) => x0 + ((Math.log10(value) - Math.log10(min)) / (Math.log10(max) - Math.log10(min))) * (x1 - x0);
  const rows = [
    ["Cost / Sol", DATA.resources.vs_s_sol.cost_usd, C.blue, 2.64],
    ["Calls / Sol", DATA.resources.vs_s_sol.api_calls, C.blue, 3.02],
    ["Cost / committee", DATA.resources.vs_m_hetero_fixed.cost_usd, C.committee, 3.62],
    ["Calls / committee", DATA.resources.vs_m_hetero_fixed.api_calls, C.committee, 4.00],
  ];
  for (const tick of [0.1, 0.25, 0.5, 1, 2]) {
    const xx = mapX(tick);
    ctx.line(xx, 2.45, xx, 4.17, { color: tick === 1 ? C.muted : C.light, width: tick === 1 ? 0.8 : 0.4, dash: tick === 1 ? "dash" : "solid" });
    ctx.text(`${tick}×`, xx - 0.18, 4.20, 0.36, 0.13, { fontSize: 4.6, align: "center" });
  }
  ctx.text("parity", mapX(1) - 0.22, 2.29, 0.44, 0.14, { fontSize: 4.6, color: C.muted, align: "center" });
  for (const [label, metric, color, yy] of rows) {
    ctx.text(label, 4.78, yy - 0.09, 0.61, 0.18, { fontSize: 5.0, align: "right" });
    ctx.line(mapX(metric.ratio_ci95[0]), yy, mapX(metric.ratio_ci95[1]), yy, { color, width: 1.35 });
    ctx.shape(ctx.pptx.ShapeType.diamond, mapX(metric.ratio) - 0.055, yy - 0.055, 0.11, 0.11, {
      fill: { color }, line: { color, width: 0.4 },
    });
    ctx.text(`${metric.ratio.toFixed(2)}×`, mapX(metric.ratio) - 0.28, yy - 0.27, 0.56, 0.16, {
      fontSize: 4.9, bold: true, color, align: "center",
    });
  }
  ctx.text("Router / baseline ratio (log scale); 95% clustered CI", x0, 4.42, x1 - x0, 0.10, {
    fontSize: 4.55, color: C.ink, align: "center",
  });
}

function buildFigure3(ctx) {
  panelHeading(ctx, "a", "System-specific rates use their own terminal populations", 0.12, 0.08, 6.95, { prefix: "F3", titleSize: 7.8 });
  addRatePanel(ctx, 1.23, 0.58, 1.67, 1.32, "coverage", "Terminal coverage", "terminal / 102 requested", true);
  addRatePanel(ctx, 3.30, 0.58, 1.67, 1.32, "unsafe", "Unsafe release", "approve / terminal nonapprove", false);
  addRatePanel(ctx, 5.37, 0.58, 1.67, 1.32, "over", "Over-refusal", "nonapprove / terminal approve", false);
  addForest(ctx);
  addResourceRatios(ctx);
  ctx.slide.addNotes(
    "Figure 3. Native PowerPoint scatter charts show denominator-explicit system-specific rates. " +
    "Paired effects and resource ratios are native lines, markers, and text read from manuscript_numbers.json. " +
    "System-specific metrics use each system's own terminal population; paired effects use the stated shared terminal records.",
  );
}

function addErrorDecomposition(ctx) {
  const falseEsc = DATA.mechanism.false_escalations;
  const unsafe = DATA.mechanism.unsafe_releases;
  const other = DATA.mechanism.terminal_errors - falseEsc.n - unsafe.n;
  const x0 = 1.16;
  const plotW = 2.10;
  const map = (count) => (count / 22) * plotW;
  const rows = [
    {
      y: 0.76,
      label: "Approve truth\n→ escalate",
      segments: [[falseEsc.screen_started_escalate, C.purple, "Terra preserved"], [falseEsc.verifier_introduced_escalate_after_screen_approve, C.navy, "Sol introduced"]],
    },
    {
      y: 1.28,
      label: "Nonapprove truth\n→ approve",
      segments: [[unsafe.both_screen_and_verifier_approved, C.coral, "Both approved"], [unsafe.screen_failed_then_verifier_approved, C.gray, "Fallback"]],
    },
    {
      y: 1.80,
      label: "Reject truth\n→ escalate",
      segments: [[other, C.purple, "Terra preserved"]],
    },
  ];
  for (const tick of [0, 5, 10, 15, 20]) {
    const xx = x0 + map(tick);
    ctx.line(xx, 0.54, xx, 2.05, { color: tick === 0 ? C.ink : C.light, width: tick === 0 ? 0.75 : 0.4 });
    ctx.text(String(tick), xx - 0.12, 2.08, 0.24, 0.14, { fontSize: 4.8, align: "center" });
  }
  for (const row of rows) {
    ctx.text(row.label, 0.15, row.y - 0.18, 0.88, 0.36, { fontSize: 5.2, align: "right" });
    let left = x0;
    for (const [count, color, label] of row.segments) {
      const width = map(count);
      ctx.shape(ctx.pptx.ShapeType.rect, left, row.y - 0.13, width, 0.26, {
        fill: { color }, line: { color: C.white, width: 0.45 },
      });
      if (count >= 3) {
        ctx.text(`${label}\n${count}`, left, row.y - 0.12, width, 0.24, {
          fontSize: 4.7, bold: true, color: C.white, align: "center",
        });
      } else {
        ctx.text(`${label} · ${count}`, left + width + 0.04, row.y - 0.09, 0.66, 0.18, {
          fontSize: 4.6, bold: true, color,
        });
      }
      left += width;
    }
  }
  ctx.text("Terminal error records", 1.45, 2.22, 1.50, 0.18, { fontSize: 5.8, align: "center" });
  ctx.text("Post-hoc route description; not causal attribution.", 1.16, 2.39, 1.65, 0.14, { fontSize: 4.5, color: C.muted });
  ctx.text(`${unsafe.n} records from ${DATA.construction.unsafe_release_independence.mothers} source papers`, 1.50, 1.48, 1.15, 0.16, {
    fontSize: 4.5, color: C.coral, align: "center",
  });
}

function addAutoclaveEvidence(ctx, examples) {
  const e = examples.autoclave;
  ctx.shape(ctx.pptx.ShapeType.rect, 3.76, 0.98, 0.39, 0.56, {
    fill: { color: C.lighter }, line: { color: C.navy, width: 1.0 }, objectName: "F4B_autoclave",
  });
  ctx.shape(ctx.pptx.ShapeType.ellipse, 3.78, 0.72, 0.35, 0.22, {
    fill: { color: C.white }, line: { color: C.navy, width: 1.0 },
  });
  ctx.line(3.95, 0.83, 4.05, 0.77, { color: C.coral, width: 1.15 });
  ctx.line(3.86, 1.39, 4.05, 1.39, { color: C.navy, width: 0.75 });
  ctx.text("autoclave\nrecord", 3.74, 1.62, 0.45, 0.30, { fontSize: 4.8, color: C.muted, align: "center", valign: "top" });

  ctx.text("REQUIRED OPERATING ENVELOPE", 4.36, 0.58, 2.55, 0.17, { fontSize: 5.1, bold: true, color: C.navy });
  ctx.line(4.36, 0.78, 7.00, 0.78, { color: C.navy, width: 0.8 });
  const slotX = 4.38;
  const slotW = 0.65;
  for (const [index, slot] of e.slots.entries()) {
    const xx = slotX + index * slotW;
    ctx.text(slot, xx, 0.92, slotW - 0.05, 0.32, { fontSize: 5.0, bold: true, align: "center" });
    ctx.line(xx + 0.05, 1.31, xx + slotW - 0.10, 1.31, { color: C.light, width: 0.65 });
    ctx.text("not established", xx, 1.39, slotW - 0.05, 0.17, { fontSize: 4.3, color: C.coral, align: "center" });
  }
  ctx.text(e.record, 4.36, 1.66, 2.64, 0.40, { fontSize: 4.85, valign: "mid" });
  ctx.line(4.36, 2.09, 7.00, 2.09, { color: C.light, width: 0.65 });
  modelNode(ctx, 4.72, 2.28, 0.12, "Terra", C.purple, "F4B_terra");
  ctx.text(e.screenDecision.toUpperCase(), 4.87, 2.20, 0.52, 0.16, { fontSize: 4.9, bold: true, color: C.coral });
  modelNode(ctx, 5.56, 2.28, 0.12, "Sol", C.navy, "F4B_sol");
  ctx.text(e.verifierDecision.toUpperCase(), 5.71, 2.20, 0.52, 0.16, { fontSize: 4.9, bold: true, color: C.coral });
  ctx.text("REFERENCE", 6.22, 2.20, 0.50, 0.16, { fontSize: 4.5, color: C.muted, align: "right" });
  ctx.text(e.referenceDecision === "escalate" ? "ASK" : e.referenceDecision.toUpperCase(), 6.77, 2.20, 0.28, 0.16, {
    fontSize: 5.1, bold: true, color: C.amber,
  });
}

function addPermutationHistogram(ctx, permutationScores) {
  const surface = DATA.construction.pivot_text_baseline;
  const perm = surface.permutation_control;
  const total = surface.total;
  const minCount = Math.floor(total * 0.20);
  const maxCount = Math.ceil(total * 0.95);
  const frequencies = new Map();
  for (const score of permutationScores) {
    const count = Math.round((score * total) / 100);
    frequencies.set(count, (frequencies.get(count) || 0) + 1);
  }
  const counts = [];
  const values = [];
  for (let count = minCount; count <= maxCount; count += 1) {
    counts.push(count);
    values.push(frequencies.get(count) || 0);
  }
  const maxFrequency = Math.max(...values);
  ctx.chart(ctx.pptx.ChartType.bar, [{ name: "Permutation draws", labels: counts.map(String), values }], 0.70, 2.83, 6.28, 1.38, {
    barDir: "col",
    barGrouping: "clustered",
    barGapWidthPct: 25,
    chartColors: [C.grayFill],
    showLegend: false,
    showTitle: false,
    showValue: false,
    catAxisHidden: true,
    catAxisLabelPos: "none",
    catAxisLineShow: true,
    catAxisLineColor: C.ink,
    catAxisLineSize: ctx.pt(0.7),
    valAxisMinVal: 0,
    valAxisMaxVal: Math.ceil((maxFrequency + 2) / 5) * 5,
    valAxisMajorUnit: 5,
    valAxisLabelFontFace: "Arial",
    valAxisLabelFontSize: ctx.pt(4.8),
    valAxisLabelColor: C.ink,
    valAxisLineColor: C.ink,
    valAxisLineSize: ctx.pt(0.7),
    valGridLine: { color: C.light, size: ctx.pt(0.45), style: "solid" },
    catGridLine: { style: "none" },
    dataBorder: { color: C.white, pt: ctx.pt(0.25) },
    chartArea: { border: { color: C.white, pt: 0 }, fill: { color: C.white, transparency: 100 } },
    plotArea: { border: { color: C.white, pt: 0 }, fill: { color: C.white, transparency: 100 } },
    objectName: "F4C_permutation_histogram",
  });

  const plotLeft = 1.04;
  const plotRight = 6.88;
  const plotTop = 2.94;
  const plotBottom = 4.01;
  const mapPct = (pct) => {
    const count = (pct / 100) * total;
    return plotLeft + ((count - minCount) / (maxCount - minCount)) * (plotRight - plotLeft);
  };
  for (const tick of [20, 30, 40, 50, 60, 70, 80, 90]) {
    const xx = mapPct(tick);
    ctx.text(String(tick), xx - 0.14, 4.13, 0.28, 0.14, { fontSize: 4.7, align: "center" });
  }
  ctx.text("Permutation\ndraws", 0.11, 3.43, 0.42, 0.30, { fontSize: 4.9, align: "center" });
  ctx.text("Three-class leave-one-source-paper-out accuracy (%)", 2.28, 4.37, 3.60, 0.18, { fontSize: 5.7, align: "center" });

  const meanX = mapPct(perm.mean_accuracy_pct);
  const p95X = mapPct(perm.p95_accuracy_pct);
  const observedX = mapPct(surface.accuracy_pct);
  ctx.line(meanX, plotTop, meanX, plotBottom, { color: C.muted, width: 0.8, dash: "dot" });
  ctx.line(p95X, plotTop, p95X, plotBottom, { color: C.muted, width: 0.9, dash: "dash" });
  ctx.line(observedX, plotTop - 0.03, observedX, plotBottom, { color: C.purple, width: 1.8 });
  ctx.shape(ctx.pptx.ShapeType.diamond, observedX - 0.065, 3.63, 0.13, 0.13, {
    fill: { color: C.purple }, line: { color: C.purple, width: 0.4 },
  });
  ctx.text(`${perm.draws} within-paper label permutations`, 0.78, 2.91, 1.52, 0.16, { fontSize: 4.9 });
  ctx.text(`mean ${perm.mean_accuracy_pct.toFixed(1)}%`, meanX - 0.42, 3.01, 0.84, 0.16, { fontSize: 4.8, color: C.muted, align: "center" });
  ctx.text(`95th percentile\n${perm.p95_accuracy_pct.toFixed(1)}%`, p95X + 0.07, 3.50, 0.70, 0.30, { fontSize: 4.8, color: C.muted });
  ctx.text(`Observed pivot-text baseline\n${surface.correct}/${surface.total} = ${surface.accuracy_pct.toFixed(1)}%`, observedX - 1.78, 3.34, 1.67, 0.34, {
    fontSize: 5.4, bold: true, color: C.purple, align: "right",
  });
  const reached = permutationScores.filter((score) => score >= surface.accuracy_pct).length;
  ctx.text(`${reached} of ${perm.draws} shuffles reached the observed score`, observedX - 1.92, 3.82, 1.82, 0.18, {
    fontSize: 4.8, color: C.purple, align: "right",
  });
}

function buildFigure4(ctx, examples, permutationScores) {
  panelHeading(ctx, "a", "All terminal errors, decomposed by observed route", 0.12, 0.08, 3.35, { prefix: "F4", titleSize: 7.7 });
  panelHeading(ctx, "b", "Both model stages can accept incomplete evidence", 3.56, 0.08, 3.52, { prefix: "F4", titleSize: 7.7 });
  addErrorDecomposition(ctx);
  addAutoclaveEvidence(ctx, examples);
  panelHeading(ctx, "c", "Surface wording predicts the labels far above the permutation control", 0.12, 2.50, 6.96, { prefix: "F4", titleSize: 7.6 });
  addPermutationHistogram(ctx, permutationScores);
  ctx.slide.addNotes(
    "Figure 4. All 29 terminal errors are decomposed by observed route. The H527 autoclave record and decisions are read from frozen runtime, truth, and secondary-analysis records. " +
    "The histogram contains all 200 within-source-paper label-permutation draws recomputed with seed 20260910; no evaluated system is rerun.",
  );
}

function buildToc(ctx) {
  flask(ctx, 0.12, 0.56, 0.45, 0.67, "TOC_flask");
  document(ctx, 0.54, 0.45, 0.72, 0.80, { edge: C.paperLine, lineWidth: 0.95, objectName: "TOC_record" });
  for (const [yy, ww] of [[0.65, 0.48], [0.81, 0.48], [0.97, 0.38]]) {
    ctx.line(0.65, yy, 0.65 + ww, yy, { color: C.muted, width: 0.75 });
  }
  ctx.shape(ctx.pptx.ShapeType.rect, 0.65, 1.06, 0.48, 0.10, {
    fill: { color: C.amberLight }, line: { color: C.amberLight, width: 0.2 },
  });
  ctx.text("plan + local record", 0.50, 1.33, 0.82, 0.18, { fontSize: 5.9, bold: true, align: "center" });

  ctx.shape(ctx.pptx.ShapeType.ellipse, 1.21, 0.64, 0.68, 0.43, {
    fill: { color: C.white }, line: { color: C.purple, width: 1.25 }, objectName: "TOC_lens",
  });
  ctx.line(1.72, 1.00, 2.00, 1.23, { color: C.purple, width: 1.25 });
  ctx.text("required\ncondition", 1.33, 0.73, 0.44, 0.24, { fontSize: 5.7, bold: true, color: C.purple, align: "center" });
  ctx.text("Does the evidence establish the condition?", 0.57, 0.13, 1.48, 0.22, { fontSize: 6.7, bold: true, align: "center" });

  const outcomes = [[0.55, "approve", "APPROVE", "PROCEED"], [0.89, "escalate", "UNRESOLVED", "ASK"], [1.23, "reject", "REJECT", "STOP"]];
  for (const [yy, state, stateLabel, action] of outcomes) {
    ctx.arrow(1.99, 0.86, 2.37, yy, { color: STATE_COLOR[state], width: 1.0 });
    statusSymbol(ctx, 2.55, yy, state, 0.105, `TOC_${state}`);
    ctx.text(stateLabel, 2.72, yy - 0.10, 0.54, 0.14, { fontSize: 4.6, bold: true, color: STATE_COLOR[state] });
    ctx.text(action, 2.72, yy + 0.02, 0.54, 0.17, { fontSize: 6.1, bold: true, color: C.ink });
  }
  ctx.slide.addNotes(
    "ChemTriage table-of-contents graphic. Native PowerPoint shapes only. Established evidence proceeds, missing evidence asks, and conflicting evidence stops.",
  );
}

const FIGURE_SPECS = [
  {
    id: "Figure1",
    file: "ChemTriage_Figure1_editable.pptx",
    base: BASE_SIZES.figure1,
    title: "ChemTriage Figure 1 editable source",
    build: (ctx, inputs) => buildFigure1(ctx, inputs.examples),
  },
  {
    id: "Figure2",
    file: "ChemTriage_Figure2_editable.pptx",
    base: BASE_SIZES.figure2,
    title: "ChemTriage Figure 2 editable source",
    build: (ctx) => buildFigure2(ctx),
  },
  {
    id: "Figure3",
    file: "ChemTriage_Figure3_editable.pptx",
    base: BASE_SIZES.figure3,
    title: "ChemTriage Figure 3 editable source",
    build: (ctx) => buildFigure3(ctx),
  },
  {
    id: "Figure4",
    file: "ChemTriage_Figure4_editable.pptx",
    base: BASE_SIZES.figure4,
    title: "ChemTriage Figure 4 editable source",
    build: (ctx, inputs) => buildFigure4(ctx, inputs.examples, inputs.permutationScores),
  },
  {
    id: "TOC",
    file: "ChemTriage_TOC_editable.pptx",
    base: BASE_SIZES.toc,
    title: "ChemTriage table-of-contents graphic editable source",
    build: (ctx) => buildToc(ctx),
  },
];

function addFigureSlide(pptx, spec, targetSize, inputs) {
  const slide = pptx.addSlide();
  const ctx = new Canvas(
    pptx,
    slide,
    spec.base.width,
    spec.base.height,
    targetSize.width,
    targetSize.height,
  );
  spec.build(ctx, inputs);
  return slide;
}

async function writeSingleDeck(spec, inputs) {
  const pptx = createPresentation(spec.base.width, spec.base.height, spec.title);
  addFigureSlide(pptx, spec, spec.base, inputs);
  const output = path.join(OUT_DIR, spec.file);
  await pptx.writeFile({ fileName: output });
  return output;
}

async function writeReviewDeck(inputs) {
  const size = BASE_SIZES.review;
  const pptx = createPresentation(size.width, size.height, "ChemTriage editable figure review deck");
  for (const spec of FIGURE_SPECS) addFigureSlide(pptx, spec, size, inputs);
  await pptx.writeFile({ fileName: REVIEW_DECK });
  return REVIEW_DECK;
}

async function main() {
  preserveWireframe();
  const examples = loadExamples();
  const perm = DATA.construction.pivot_text_baseline.permutation_control;
  const permutationScores = loadPermutationScores(perm.draws, perm.seed);
  assertInputs(permutationScores);
  const inputs = { examples, permutationScores };
  const outputs = [];
  for (const spec of FIGURE_SPECS) outputs.push(await writeSingleDeck(spec, inputs));
  outputs.push(await writeReviewDeck(inputs));
  outputs.unshift(WIREFRAME);
  for (const output of outputs) console.log(output);
}

main().catch((error) => {
  console.error(error.stack || String(error));
  process.exitCode = 1;
});
