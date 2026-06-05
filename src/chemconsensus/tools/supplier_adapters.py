"""Search-based supplier adapter framework for catalog enrichment.

Adapter Extension Guide
-----------------------
To add a new supplier, implement the ``SupplierAdapterProtocol`` and
register it in ``SUPPLIER_ADAPTERS``.  See ``ExampleCustomAdapter`` at
the bottom of this file for a complete template.
"""

from __future__ import annotations

from copy import deepcopy
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Protocol, runtime_checkable

from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.fisher_adapter import enrich_fisher_candidate, search_fisher_catalog
from chemconsensus.tools.search import search_web
from chemconsensus.tools.sigma_enrichment import discover_sigma_candidate
from chemconsensus.tools.supplier_browser import browser_fetch_available
from chemconsensus.tools.supplier_name_variants import build_supplier_name_variants
from chemconsensus.tools.tci_adapter import enrich_tci_candidate, search_tci_catalog

_PURITY_CONTEXT_RE = re.compile(
    r"(?:(?:purity|analysis method|assay)[^.\n:]{0,30}[:\s])"
    r"(?P<purity>(?:≥|<=|>=|>|<|≤|=)?\s*\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\s*\+?\s*(?:%|wt\.?\s*%)\s*(?:min(?:imum)?|max(?:imum)?)?)",
    re.IGNORECASE,
)
_PURITY_INLINE_RE = re.compile(
    r"(?P<purity>(?:≥|<=|>=|>|<|≤|=)?\s*\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\s*\+?\s*(?:%|wt\.?\s*%)\s*(?:min(?:imum)?|max(?:imum)?)?)",
    re.IGNORECASE,
)
_PURITY_PREFIX_QUALIFIER_RE = re.compile(
    r"(?P<qualifier>min(?:imum)?|max(?:imum)?)\s*(?P<value>\d+(?:\.\d+)?)\s*(?:%|wt\.?\s*%)",
    re.IGNORECASE,
)
_PURITY_COMPARATOR_RE = re.compile(
    r"(?P<op>≥|<=|>=|>|<|≤|=)\s*(?P<value>\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?)\s*(?:%|wt\.?\s*%)",
    re.IGNORECASE,
)
_PURITY_VALUE_RE = re.compile(
    r"(?P<value>\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?)\s*(?P<plus>\+)?\s*(?:%|wt\.?\s*%)",
    re.IGNORECASE,
)
_MOLAR_SOLUTION_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\s*(?:m|molar)\b|\bm/\d+\b)",
    re.IGNORECASE,
)
_PERCENT_FORMULATION_RE = re.compile(
    r"\b\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\s*%\s*"
    r"(?:v/v|w/v|w/w|vol/?vol|wt/?vol|wt/?wt)\b",
    re.IGNORECASE,
)
_FORMULATION_SOLVENT_RE = re.compile(
    r"\b(?:in|with)\s+(?:water|methanol|ethanol|isopropanol|2-propanol|hexanes?|heptane|thf|tetrahydrofuran|ether|diethyl ether|mineral oil|toluene|xylene)\b",
    re.IGNORECASE,
)
_CAS_VARIANT_ALLOWED_TOKENS = {
    "0",
    "1",
    "2",
    "3",
    "4",
    "4a",
    "5",
    "6",
    "7",
    "8",
    "9",
    "acs",
    "acros",
    "acroseal",
    "aesar",
    "alfa",
    "and",
    "anhydrous",
    "basis",
    "balance",
    "beads",
    "ca",
    "certified",
    "chemical",
    "chemicals",
    "chlorobenzoic",
    "carbonate",
    "crystalline",
    "crystals",
    "decahydrate",
    "dihydrate",
    "dimer",
    "extra",
    "fisher",
    "fluka",
    "grade",
    "granular",
    "heptahydrate",
    "hexahydrate",
    "hplc",
    "hydrate",
    "i",
    "ii",
    "iii",
    "iv",
    "labchem",
    "light",
    "lumps",
    "macron",
    "material",
    "mesh",
    "medical",
    "metal",
    "metals",
    "methf",
    "monohydrate",
    "n",
    "nonahydrate",
    "octahydrate",
    "pentahydrate",
    "pentane",
    "pd",
    "pt",
    "propylene",
    "powder",
    "pure",
    "purified",
    "reagent",
    "ricca",
    "scientific",
    "solution",
    "solid",
    "spectrum",
    "sodium",
    "stab",
    "stabilized",
    "tetrahydrate",
    "thermo",
    "thf",
    "toluene",
    "trace",
    "trihydrate",
    "type",
    "ru",
    "v",
    "vi",
    "vii",
    "viii",
    "ix",
    "x",
    "in",
    "water",
    "dry",
    "honeywell",
    "hexanes",
    "ether",
}
_PERCENT_VALUE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?)\s*)?%")
_METAL_CONTENT_AFTER_RE = re.compile(
    r"(?P<value>\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?)\s*%\s*(?P<metal>pd|pt|rh|ru|ir|ni|cu|fe|hg|ag|au)\b",
    re.IGNORECASE,
)
_METAL_CONTENT_BEFORE_RE = re.compile(
    r"(?P<metal>pd|pt|rh|ru|ir|ni|cu|fe|hg|ag|au)\s*(?P<value>\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?)\s*%\s*(?:min)?",
    re.IGNORECASE,
)
_GRADE_HINTS = (
    "ACS reagent",
    "HPLC grade",
    "Laboratory Reagent",
    "ReagentPlus",
    "reagent grade",
    "analytical standard",
    "for analysis",
    "puriss.",
    "absolute",
    "synthesis grade",
    "molecular biology",
)
_METAL_SYMBOL_NAMES = {
    "ag": "silver",
    "au": "gold",
    "cu": "copper",
    "fe": "iron",
    "hg": "mercury",
    "ir": "iridium",
    "ni": "nickel",
    "pd": "palladium",
    "pt": "platinum",
    "rh": "rhodium",
    "ru": "ruthenium",
}
_ACTIVE_METAL_NAMES = (
    "gold",
    "iridium",
    "iron",
    "mercury",
    "nickel",
    "palladium",
    "platinum",
    "rhodium",
    "ruthenium",
    "silver",
)
_SUPPORT_MATERIAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bon\s+activated carbon\b", re.IGNORECASE), "activated carbon"),
    (re.compile(r"\bon\s+carbon\b", re.IGNORECASE), "carbon"),
    (re.compile(r"\bon\s+charcoal\b", re.IGNORECASE), "charcoal"),
    (re.compile(r"\bon\s+alumina\b", re.IGNORECASE), "alumina"),
    (re.compile(r"\bon\s+silica\b", re.IGNORECASE), "silica"),
    (re.compile(r"\bon\s+barium sulfate\b", re.IGNORECASE), "barium sulfate"),
    (re.compile(r"\bon\s+calcium carbonate\b", re.IGNORECASE), "calcium carbonate"),
)
_CAS_RE = re.compile(r"(?<!\d)\d{2,7}-\d{2}-\d(?!\d)")
_ELEMENTAL_METAL_QUERY_RE = re.compile(r"^(?P<element>[a-z]+)\s+metal$", re.IGNORECASE)
_NONREAGENT_PRODUCT_TITLE_RE = re.compile(
    r"\b(generator|apparatus|device|instrument|accessory|adapter|controller|pump|manifold|assembly)\b",
    re.IGNORECASE,
)
_TCI_CATEGORY_RE = re.compile(r"https?://www\.tcichemicals\.com/(?P<locale>[A-Z]{2})/(?:en|ja)/c/[^/?#]+", re.IGNORECASE)
_TCI_PRODUCT_NUMBER_RE = re.compile(r"Product Number[:\s]+(?P<code>[A-Z0-9-]+)", re.IGNORECASE)
_FISHER_PRODUCT_CODE_RE = re.compile(r"https?://www\.fishersci\.com/shop/products/[^/?#]+/(?P<code>[^/?#]+)", re.IGNORECASE)
_SEARCH_TIMEOUT = 4.0
_SEARCH_BACKENDS = ("google", "brave", "yandex")
_SEARCH_CACHE = Path(os.environ.get("CHEMCONSENSUS_SUPPLIER_SEARCH_CACHE", "data/cache/supplier_search_cache.json"))
_SEARCH_CACHE_DATA: dict[str, list[dict[str, Any]]] | None = None
_SUPPLIER_RECORD_DIRS: dict[str, Path] = {
    "pubchem": Path("data/knowledge_base/supplier_sds/base"),
    "sigma-aldrich": Path("data/knowledge_base/supplier_sds/sigma"),
    "fisher-scientific": Path("data/knowledge_base/supplier_sds/fisher"),
    "tci": Path("data/knowledge_base/supplier_sds/tci"),
    "acros-organics": Path("data/knowledge_base/supplier_sds/acros"),
    "alfa-aesar": Path("data/knowledge_base/supplier_sds/alfa"),
}
_COMMON_ALIASES: dict[str, tuple[str, ...]] = {
    "2-butanone": ("methyl ethyl ketone", "MEK"),
    "2-propanol": ("isopropanol", "isopropyl alcohol"),
    "binap": ("2,2'-bis(diphenylphosphino)-1,1'-binaphthyl",),
    "boc anhydride": ("di-tert-butyl dicarbonate", "Boc2O"),
    "cbz chloride": ("benzyl chloroformate", "carbobenzyloxy chloride"),
    "copper sulfate": ("copper(II) sulfate", "cupric sulfate", "copper sulfate pentahydrate"),
    "dmap": ("4-dimethylaminopyridine", "4-(dimethylamino)pyridine"),
    "dbu": ("1,8-diazabicyclo[5.4.0]undec-7-ene",),
    "dcc": ("dicyclohexylcarbodiimide", "N,N'-dicyclohexylcarbodiimide"),
    "dess-martin periodinane": ("Dess-Martin periodinane", "DMP"),
    "dichloromethane": ("methylene chloride", "methylene dichloride"),
    "dibal-h": ("diisobutylaluminum hydride", "diisobutylaluminium hydride", "DIBAL-H", "DIBAH"),
    "diglyme": ("diethylene glycol dimethyl ether",),
    "dimethylacetamide": ("N,N-dimethylacetamide", "DMAc", "DMA"),
    "dimethyl sulfoxide": ("DMSO", "dimethyl sulphoxide"),
    "dimethylformamide": ("N,N-dimethylformamide", "DMF"),
    "diisopropylethylamine": ("N,N-diisopropylethylamine", "DIPEA", "Huenig's base"),
    "edc": ("1-ethyl-3-(3-dimethylaminopropyl)carbodiimide", "1-ethyl-3-(3-dimethylaminopropyl)carbodiimide hydrochloride", "EDC HCl"),
    "edta": ("ethylenediaminetetraacetic acid",),
    "l-selectride": ("lithium tri-sec-butylborohydride", "lithium tri-sec-butylborohydride solution", "L-Selectride"),
    "ferric chloride": ("iron(III) chloride", "ferric chloride hexahydrate"),
    "formaldehyde": ("formalin", "formaldehyde solution"),
    "grubbs catalyst": ("Grubbs catalyst", "benzylidene-bis(tricyclohexylphosphine)dichlororuthenium"),
    "hatu": ("O-(7-azabenzotriazol-1-yl)-N,N,N',N'-tetramethyluronium hexafluorophosphate",),
    "hbtu": ("O-benzotriazol-1-yl-N,N,N',N'-tetramethyluronium hexafluorophosphate",),
    "hexane": ("hexanes",),
    "hoveyda-grubbs catalyst": ("Hoveyda-Grubbs catalyst", "Hoveyda-Grubbs catalyst, 2nd generation"),
    "1-hydroxybenzotriazole": ("HOBt", "1-hydroxy-1H-benzotriazole"),
    "chromium trioxide": ("chromium(VI) oxide",),
    "m-cpba": ("meta-chloroperoxybenzoic acid", "3-chloroperoxybenzoic acid", "mCPBA"),
    "methyl iodide": ("iodomethane",),
    "methyl tert-butyl ether": ("MTBE",),
    "fmoc chloride": ("9-fluorenylmethyl chloroformate",),
    "mercury chloride": ("mercuric chloride", "mercury(II) chloride"),
    "n-butanol": ("1-butanol", "butyl alcohol"),
    "n-methyl-2-pyrrolidone": ("NMP", "1-methyl-2-pyrrolidinone"),
    "nickel chloride": ("nickel(II) chloride", "nickel chloride hexahydrate"),
    "osmium tetroxide": ("osmium(VIII) oxide",),
    "palladium acetate": ("palladium(II) acetate",),
    "palladium chloride": ("palladium(II) chloride",),
    "palladium on carbon": ("10% palladium on activated carbon", "palladium, 10% on carbon"),
    "p-toluenesulfonic acid": ("p-toluenesulfonic acid monohydrate", "p-toluenesulphonic acid", "PTSA"),
    "pivaloyl chloride": ("trimethylacetyl chloride",),
    "phenyl lithium": ("phenyllithium", "phenyl lithium"),
    "phenylboronic acid": ("benzeneboronic acid",),
    "phosphoric acid": ("orthophosphoric acid",),
    "phosphorus pentachloride": ("phosphorus(V) chloride",),
    "potassium trifluoroborate": ("potassium trifluoroborate",),
    "potassium tert-butoxide": ("potassium t-butoxide",),
    "lead nitrate": ("lead(II) nitrate",),
    "samarium diiodide": ("samarium(II) iodide", "Kagan reagent"),
    "selenium dioxide": ("selenium(IV) oxide",),
    "sodium methoxide": ("sodium methylate",),
    "tempo": ("2,2,6,6-tetramethylpiperidine 1-oxyl", "TEMPO"),
    "tert-butyllithium": ("tert-butyl lithium", "tert-BuLi", "t-butyllithium"),
    "tert-butanol": ("t-butanol", "2-methyl-2-propanol", "tert-butyl alcohol"),
    "tetrahydrofuran": ("THF",),
    "titanium tetrachloride": ("titanium(IV) chloride",),
    "triflic acid": ("trifluoromethanesulfonic acid",),
    "trimethylsilyl chloride": ("chlorotrimethylsilane", "TMSCl"),
    "tributyltin hydride": ("tri-n-butyltin hydride", "tributylstannane"),
}
_ELEMENTAL_METAL_COMPOUND_TOKENS = {
    "acetate",
    "azide",
    "bicarbonate",
    "borohydride",
    "bromide",
    "carbonate",
    "chloride",
    "cyanide",
    "fluoride",
    "formate",
    "hydride",
    "hydroxide",
    "iodide",
    "nitrate",
    "nitrite",
    "oxide",
    "periodate",
    "permanganate",
    "phosphate",
    "phosphite",
    "sulfate",
    "sulfide",
    "sulfite",
    "tartrate",
    "tert",
    "trifluoroborate",
}


def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokenize(text: str) -> set[str]:
    return {token for token in _normalize_text(text).split() if token}


def _extract_cas(*texts: str) -> str | None:
    for text in texts:
        if not text:
            continue
        match = _CAS_RE.search(text)
        if match:
            return match.group(0)
    return None


def _normalize_purity_value(text: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return None

    match = _PURITY_COMPARATOR_RE.search(cleaned)
    if match:
        op = match.group("op")
        if op in {"=", ">="}:
            op = "≥"
        elif op == "<=":
            op = "≤"
        return f'{op}{match.group("value")}%'

    match = _PURITY_PREFIX_QUALIFIER_RE.search(cleaned)
    if match:
        op = "≥" if match.group("qualifier").lower().startswith("min") else "≤"
        return f'{op}{match.group("value")}%'

    match = _PURITY_VALUE_RE.search(cleaned)
    if not match:
        return None

    value = match.group("value")
    if match.group("plus"):
        return f">{value}%"

    prefix = cleaned[: match.start()].lower()
    suffix = cleaned[match.end() :].lower()
    if re.search(r"\bmin(?:imum)?\b", prefix) or re.search(r"\bmin(?:imum)?\b", suffix):
        return f"≥{value}%"
    if re.search(r"\bmax(?:imum)?\b", prefix) or re.search(r"\bmax(?:imum)?\b", suffix):
        return f"≤{value}%"
    return f"{value}%"


def _extract_purity(text: str) -> str | None:
    match = _PURITY_CONTEXT_RE.search(text)
    if match:
        normalized = _normalize_purity_value(match.group("purity"))
        if normalized:
            return normalized
    match = _PURITY_INLINE_RE.search(text[:200])
    if not match:
        return None
    return _normalize_purity_value(match.group("purity"))


def _extract_grade(text: str) -> str | None:
    lower = text.lower()
    for hint in _GRADE_HINTS:
        if hint.lower() in lower:
            return hint
    return None


def _clean_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip(" -|")
    return title


def _extract_percent_values(*texts: Any) -> list[float]:
    values: list[float] = []
    for text in texts:
        if text in (None, "", [], {}):
            continue
        for match in _PERCENT_VALUE_RE.finditer(str(text)):
            for group in match.groups():
                if group in (None, ""):
                    continue
                try:
                    values.append(float(group))
                except ValueError:
                    continue
    return values


def _extract_support_material(text: str) -> str | None:
    for pattern, support in _SUPPORT_MATERIAL_PATTERNS:
        if pattern.search(text):
            return support
    return None


def _extract_active_metal_name(product_title: str, query_name: str) -> str | None:
    title_lower = product_title.lower()
    query_lower = query_name.lower()
    for metal in _ACTIVE_METAL_NAMES:
        if metal in title_lower or metal in query_lower:
            return metal
    for pattern in (_METAL_CONTENT_AFTER_RE, _METAL_CONTENT_BEFORE_RE):
        match = pattern.search(product_title)
        if match:
            return _METAL_SYMBOL_NAMES.get(match.group("metal").lower())
    return None


def _extract_metal_content_percent(product_title: str) -> str | None:
    for pattern in (_METAL_CONTENT_AFTER_RE, _METAL_CONTENT_BEFORE_RE):
        match = pattern.search(product_title)
        if match:
            return f"{match.group('value')}%"
    return None


def _extract_structured_title_fields(record: Mapping[str, Any]) -> dict[str, Any]:
    product_title = str(record.get("product_title") or "").strip()
    query_name = str(
        record.get("query_name")
        or record.get("name")
        or record.get("supplier_search_variant")
        or ""
    ).strip()
    if not product_title:
        return {}

    title_lower = product_title.lower()
    support_material = _extract_support_material(product_title)
    active_metal = _extract_active_metal_name(product_title, query_name)
    metal_content_percent = _extract_metal_content_percent(product_title)
    if metal_content_percent is None and support_material:
        percent_values = _extract_percent_values(record.get("purity"), product_title)
        if percent_values:
            metal_content_percent = f"{min(percent_values):g}%"
    purity_basis = None
    if "metals basis" in title_lower:
        purity_basis = "metals basis"
    elif support_material and metal_content_percent:
        purity_basis = "supported catalyst loading"
    elif metal_content_percent and active_metal:
        purity_basis = "metal content"

    structured: dict[str, Any] = {}
    if support_material:
        structured["support_material"] = support_material
        structured["supported_catalyst"] = True
    if active_metal:
        structured["active_metal"] = active_metal
    if metal_content_percent:
        structured["metal_content_percent"] = metal_content_percent
    if purity_basis:
        structured["purity_basis"] = purity_basis
    return structured


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


def _is_safe_supplier_descriptor_token(token: str) -> bool:
    return token in _CAS_VARIANT_ALLOWED_TOKENS or token.isdigit() or bool(re.fullmatch(r"\d+[a-z]+", token))


def _title_allows_supplier_cas_variant(query_name: str, product_title: str) -> bool:
    query_tokens = _tokenize(query_name)
    title_tokens = _tokenize(product_title)
    if not query_tokens or not title_tokens:
        return False
    if not query_tokens.issubset(title_tokens):
        return False
    extra_tokens = title_tokens - query_tokens
    return bool(extra_tokens) and all(_is_safe_supplier_descriptor_token(token) for token in extra_tokens)


def _title_contains_only_supplier_descriptors(query_name: str, product_title: str) -> bool:
    query_tokens = _tokenize(query_name)
    title_tokens = _tokenize(product_title)
    if not query_tokens or not title_tokens:
        return False
    if not query_tokens.issubset(title_tokens):
        return False
    extra_tokens = title_tokens - query_tokens
    return all(_is_safe_supplier_descriptor_token(token) for token in extra_tokens)


def _introduces_forbidden_specific_variant(query_name: str, product_title: str) -> bool:
    query_lower = query_name.strip().lower()
    title_lower = product_title.strip().lower()
    if query_lower == "mercury chloride":
        return "mercury(i)" in title_lower or "mercurous" in title_lower
    return False


def _is_nonreagent_catalog_product_title(product_title: str) -> bool:
    return bool(_NONREAGENT_PRODUCT_TITLE_RE.search(product_title or ""))


def _matches_elemental_metal_query(query_name: str, product_title: str) -> bool:
    match = _ELEMENTAL_METAL_QUERY_RE.match(_normalize_text(query_name))
    if not match:
        return True
    element = match.group("element")
    title_tokens = _tokenize(product_title)
    if element not in title_tokens:
        return False
    if title_tokens & _ELEMENTAL_METAL_COMPOUND_TOKENS:
        return False
    return True


def collect_supplier_review_reasons(record: Mapping[str, Any]) -> list[str]:
    query_name = str(
        record.get("query_name")
        or record.get("name")
        or record.get("supplier_search_variant")
        or ""
    ).strip().lower()
    product_title = str(record.get("product_title") or "").strip()
    title_lower = product_title.lower()
    purity = record.get("purity")
    is_percent_formulation = bool(_PERCENT_FORMULATION_RE.search(title_lower))
    is_solvent_borne = bool(_FORMULATION_SOLVENT_RE.search(title_lower))
    is_aqueous_named_formulation = bool(
        "water" in title_lower
        and "water" not in query_name
        and ("saturated" in title_lower or " aqueous" in title_lower or title_lower.endswith(" water"))
    )

    reasons: list[str] = []
    if "topical" in title_lower:
        reasons.append("product title indicates a topical formulation")
    if "for aoac" in title_lower or (" for " in title_lower and "method" in title_lower):
        reasons.append("product title indicates a method-specific formulation")
    if ("solution" in title_lower or "soln" in title_lower) and "solution" not in query_name and "soln" not in query_name:
        reasons.append("product title indicates a prepared solution")
    if _MOLAR_SOLUTION_RE.search(title_lower):
        reasons.append("product title indicates a molar formulation")
    if (is_solvent_borne or is_aqueous_named_formulation) and "water" not in query_name:
        reasons.append("product title indicates a solvent-borne formulation")
    if "buffer" in title_lower and "buffer" not in query_name:
        reasons.append("product title indicates a buffer formulation")
    if "dispersion" in title_lower and "dispersion" not in query_name:
        reasons.append("product title indicates a prepared dispersion")
    if "suspension" in title_lower and "suspension" not in query_name:
        reasons.append("product title indicates a prepared suspension")
    if "denatured" in title_lower and "denatured" not in query_name:
        reasons.append("product title indicates a denatured formulation")
    if (
        "isotopic" in title_lower
        or "deuterated" in title_lower
        or re.search(r"-d(?:\\{|\\s)?\\d+", title_lower)
    ):
        reasons.append("product title indicates an isotopically labeled formulation")

    is_solution_like = (
        ("solution" in title_lower or "soln" in title_lower) and "solution" not in query_name and "soln" not in query_name
    ) or (
        " aq." in title_lower or "aq " in title_lower
    ) or bool(_MOLAR_SOLUTION_RE.search(title_lower)) or is_percent_formulation or is_solvent_borne or is_aqueous_named_formulation
    is_supported_catalyst_like = "on carbon" in title_lower
    has_metal_content_marker = bool(_METAL_CONTENT_AFTER_RE.search(product_title) or _METAL_CONTENT_BEFORE_RE.search(product_title))
    is_metal_loading_like = (
        is_supported_catalyst_like
        or "metals basis" in title_lower
        or has_metal_content_marker
    )

    title_primary_purity = _extract_purity(product_title)
    title_percent_values = _extract_percent_values(product_title)
    primary_title_percent_values = _extract_percent_values(title_primary_purity)
    purity_percent_values = _extract_percent_values(purity)
    if is_solution_like and primary_title_percent_values:
        percent_values = primary_title_percent_values
    elif is_solution_like and title_percent_values:
        percent_values = title_percent_values
    else:
        percent_values = purity_percent_values or title_percent_values
    if percent_values and "%" not in query_name:
        min_percent = min(percent_values)
        if min_percent < 20.0:
            if not is_metal_loading_like:
                reasons.append(f"listed concentration is dilute ({min_percent:g}%)")
        elif is_solution_like:
            reasons.append(f"listed concentration is a concentration-specific formulation ({min_percent:g}%)")
        elif min_percent < 90.0 and not is_metal_loading_like and not str(purity or "").strip().startswith(("≥", ">", "=")):
            reasons.append(f"listed concentration is a concentration-specific formulation ({min_percent:g}%)")

    return _dedupe_preserve_order(reasons)


def _resolve_candidate_purity(candidate: Mapping[str, Any]) -> str | None:
    raw_purity = _normalize_purity_value(str(candidate.get("purity") or ""))
    title_purity = _extract_purity(str(candidate.get("product_title") or ""))
    title_lower = str(candidate.get("product_title") or "").lower()

    if raw_purity and title_purity:
        if (
            "solution" in title_lower
            or "soln" in title_lower
            or " aq." in title_lower
            or "aq " in title_lower
            or _PERCENT_FORMULATION_RE.search(title_lower)
        ):
            return title_purity
        if "-" in title_purity and "-" not in raw_purity:
            return title_purity
        if "min" in title_lower and raw_purity.startswith(("≤", "<")) and title_purity.startswith(("≥", ">")):
            return title_purity
        if "max" in title_lower and raw_purity.startswith(("≥", ">")) and title_purity.startswith(("≤", "<")):
            return title_purity
    return raw_purity or title_purity


def _resolve_record_purity(candidate: Mapping[str, Any], resolved_purity: str | None) -> str | None:
    if not resolved_purity:
        return None

    query_name = str(
        candidate.get("query_name")
        or candidate.get("name")
        or candidate.get("supplier_search_variant")
        or ""
    ).strip().lower()
    product_title = str(candidate.get("product_title") or "").strip().lower()

    bool(_PERCENT_FORMULATION_RE.search(product_title))
    is_molar_formulation = bool(_MOLAR_SOLUTION_RE.search(product_title))
    bool(_FORMULATION_SOLVENT_RE.search(product_title))
    has_use_case_marker = bool(re.search(r"\[for [^\]]+\]", product_title)) or "for detection" in product_title
    has_percent_in_solvent = "%" in product_title and " in " in product_title

    percent_values = _extract_percent_values(product_title, resolved_purity)
    min_percent = min(percent_values) if percent_values else None
    if (
        has_percent_in_solvent
        and has_use_case_marker
        and min_percent is not None
        and min_percent < 20.0
        and "%" not in query_name
    ):
        return None
    if is_molar_formulation and "%" not in query_name:
        return None
    return resolved_purity


def _resolve_candidate_density(
    fallback_record: Mapping[str, Any],
    candidate_record: Mapping[str, Any],
) -> float | None:
    candidate_density = candidate_record.get("density_g_ml")
    fallback_density = fallback_record.get("density_g_ml")

    try:
        candidate_value = float(candidate_density) if candidate_density not in (None, "") else None
    except (TypeError, ValueError):
        candidate_value = None
    try:
        fallback_value = float(fallback_density) if fallback_density not in (None, "") else None
    except (TypeError, ValueError):
        fallback_value = None

    reference_values = _collect_reference_densities(fallback_record, candidate_record)
    reference_density = None
    if reference_values:
        ordered = sorted(reference_values)
        reference_density = ordered[len(ordered) // 2]
    if reference_density is None:
        reference_density = fallback_value

    if candidate_value is None:
        return reference_density
    if candidate_value <= 0.0 or candidate_value > 25.0:
        return reference_density
    if reference_density and reference_density > 0.0:
        ratio = candidate_value / reference_density
        if ratio > 1.75 or ratio < 0.55:
            return reference_density
    return candidate_value


def _collect_reference_densities(
    fallback_record: Mapping[str, Any],
    candidate_record: Mapping[str, Any],
) -> list[float]:
    values: list[float] = []

    fallback_density = fallback_record.get("density_g_ml")
    try:
        if fallback_density not in (None, ""):
            fallback_value = float(fallback_density)
            if 0.0 < fallback_value <= 25.0:
                values.append(fallback_value)
    except (TypeError, ValueError):
        pass

    name = str(
        fallback_record.get("name")
        or candidate_record.get("query_name")
        or candidate_record.get("name")
        or candidate_record.get("supplier_search_variant")
        or ""
    ).strip()
    if not name:
        return values

    slug = slugify_record_name(name)
    current_supplier = str(candidate_record.get("supplier") or "").strip().lower()
    current_dir = _SUPPLIER_RECORD_DIRS.get(current_supplier)
    for supplier_dir in _SUPPLIER_RECORD_DIRS.values():
        if current_dir is not None and supplier_dir == current_dir:
            continue
        record_path = supplier_dir / f"{slug}.json"
        if not record_path.exists():
            continue
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        density = record.get("density_g_ml")
        try:
            density_value = float(density) if density not in (None, "") else None
        except (TypeError, ValueError):
            density_value = None
        if density_value is not None and 0.0 < density_value <= 25.0:
            values.append(density_value)
    return values


def _boost_page_extraction_confidence(record: Mapping[str, Any], reasons: list[str]) -> float | None:
    confidence = record.get("capture_confidence")
    try:
        normalized = float(confidence) if confidence not in (None, "") else None
    except (TypeError, ValueError):
        normalized = None
    if normalized is None:
        return None

    supplier = str(record.get("supplier") or "").strip().lower()
    method = str(record.get("source_capture_method") or "").strip().lower()
    if reasons:
        return normalized
    if supplier not in {"fisher-scientific", "acros-organics", "alfa-aesar"}:
        return normalized
    if "page-extraction" not in method:
        return normalized
    return max(normalized, 0.82)


def apply_supplier_quality_review(record: Mapping[str, Any]) -> dict[str, Any]:
    updated = dict(record)
    existing_reasons = updated.get("review_reasons")
    seeded_reasons = [str(reason).strip() for reason in existing_reasons if str(reason).strip()] if isinstance(existing_reasons, list) else []
    reasons = _dedupe_preserve_order(seeded_reasons + collect_supplier_review_reasons(updated))
    boosted_confidence = _boost_page_extraction_confidence(updated, reasons)
    if boosted_confidence is not None:
        updated["capture_confidence"] = round(boosted_confidence, 3)
    if reasons:
        updated["review_reasons"] = reasons
    else:
        updated.pop("review_reasons", None)

    confidence = updated.get("capture_confidence")
    try:
        low_confidence = float(confidence) < 0.75 if confidence not in (None, "") else False
    except (TypeError, ValueError):
        low_confidence = False
    method = str(updated.get("source_capture_method") or "").strip().lower()
    capture_status = str(updated.get("capture_status") or "").strip().lower()
    preserve_existing_review = bool(updated.get("needs_review")) and (
        "manual" in method or capture_status not in {"", "success"}
    )
    updated["needs_review"] = preserve_existing_review or low_confidence or bool(reasons)
    return updated


def _ensure_cache_loaded() -> dict[str, list[dict[str, Any]]]:
    global _SEARCH_CACHE_DATA
    if _SEARCH_CACHE_DATA is not None:
        return _SEARCH_CACHE_DATA
    if _SEARCH_CACHE.exists():
        try:
            _SEARCH_CACHE_DATA = json.loads(_SEARCH_CACHE.read_text(encoding="utf-8"))
        except Exception:
            _SEARCH_CACHE_DATA = {}
    else:
        _SEARCH_CACHE_DATA = {}
    return _SEARCH_CACHE_DATA


def _persist_cache() -> None:
    cache = _ensure_cache_loaded()
    _SEARCH_CACHE.parent.mkdir(parents=True, exist_ok=True)
    _SEARCH_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _cached_supplier_search(query: str, *, max_results: int, backend: str) -> list[dict[str, Any]]:
    cache = _ensure_cache_loaded()
    cache_key = f"{backend}:{max_results}:{query}"
    if cache_key in cache:
        return list(cache[cache_key])
    results = search_web(
        query,
        max_results=max_results,
        timeout=_SEARCH_TIMEOUT,
        backend=backend,
    )
    cache[cache_key] = list(results)
    _persist_cache()
    return results


def _search_supplier_query(query: str, *, max_results: int) -> list[dict[str, Any]]:
    combined: list[dict[str, Any]] = []
    seen: set[str] = set()
    for backend in _SEARCH_BACKENDS:
        results = _cached_supplier_search(query, max_results=max_results, backend=backend)
        for result in results:
            href = str(result.get("href") or "").strip()
            key = href or repr(sorted(result.items()))
            if key in seen:
                continue
            seen.add(key)
            combined.append(result)
        if len(combined) >= max_results:
            break
    return combined


@runtime_checkable
class SupplierAdapterProtocol(Protocol):
    """Protocol that all supplier adapters must satisfy.

    Implement this protocol to add a new supplier to ChemConsensus.
    See ``ExampleCustomAdapter`` at the bottom of this file for a
    complete working template.

    Required attributes:
        supplier:  Canonical lowercase supplier name (e.g. "my-supplier").

    Required methods:
        discover:  Given a reagent name + fallback record, return a
                   candidate dict with at minimum {product_url, supplier,
                   product_title} or None if not found.
        generate_name_variants:  Return alternative names for search.
        accepts_url:  Return True if a URL belongs to this supplier.

    Optional methods (checked via ``hasattr`` in the pipeline):
        fetch_html:  Fetch raw HTML from a product URL.
        parse_html:  Parse raw HTML into a structured record dict.
    """

    supplier: str

    def discover(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any],
        *,
        max_results: int = 8,
    ) -> dict[str, Any] | None:
        """Discover a product URL for the given reagent.

        Returns a candidate dict with keys:
          - supplier (str): canonical supplier name
          - product_url (str): full product page URL
          - product_title (str): human-readable title
          - product_code (str | None): supplier SKU
          - cas_number (str | None): CAS registry number
          - capture_confidence (float): 0.0 – 1.0
        Or None if not found.
        """
        ...

    def generate_name_variants(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        """Return a list of name variants to search for."""
        ...

    def accepts_url(self, url: str) -> bool:
        """Return True if the URL belongs to this supplier's domain."""
        ...


@dataclass(slots=True)
class SupplierSearchAdapter:
    supplier: str
    domains: tuple[str, ...]
    brand_terms: tuple[str, ...]
    product_patterns: tuple[re.Pattern[str], ...]
    sds_patterns: tuple[re.Pattern[str], ...] = ()
    aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    min_score: float = 4.0
    require_product_code: bool = False

    def generate_name_variants(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        canonical = reagent_name.strip()
        static_aliases = tuple(_COMMON_ALIASES.get(canonical.lower(), ())) + tuple(self.aliases.get(canonical.lower(), ()))
        return build_supplier_name_variants(
            canonical,
            fallback_record=fallback_record,
            static_aliases=static_aliases,
        )

    def build_queries(
        self,
        reagent_name: str,
        fallback_cas: str | None,
        *,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        queries: list[str] = []
        site_constraint = " OR ".join(f"site:{domain}" for domain in self.domains)
        for variant in self.generate_name_variants(reagent_name, fallback_record=fallback_record):
            brand_query = " ".join(self.brand_terms)
            if fallback_cas:
                queries.append(f"{variant} {brand_query} {fallback_cas} {site_constraint}")
                queries.append(f"{variant} {brand_query} {fallback_cas}")
                queries.append(f"{variant} {fallback_cas} {site_constraint}")
            queries.append(f"\"{variant}\" {site_constraint}")
            queries.append(f"{variant} {brand_query} {site_constraint}")
            queries.append(f"{variant} {brand_query}")
            queries.append(f"{variant} {site_constraint}")
        deduped: list[str] = []
        seen: set[str] = set()
        for query in queries:
            normalized = query.lower().strip()
            if normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(query)
        return deduped

    def accepts_url(self, url: str) -> bool:
        lowered = url.lower()
        return any(domain in lowered for domain in self.domains)

    def extract_product_code(self, url: str) -> str | None:
        for pattern in self.product_patterns + self.sds_patterns:
            match = pattern.search(url)
            if match:
                return match.group("code")
        return None

    def derive_product_url(self, url: str) -> str:
        return url

    def derive_sds_url(self, url: str) -> str | None:
        for pattern in self.sds_patterns:
            if pattern.search(url):
                return url
        return None

    def score_result(self, reagent_name: str, fallback_cas: str | None, result: Mapping[str, Any]) -> float:
        href = str(result.get("href") or "")
        title = _clean_title(str(result.get("title") or ""))
        body = str(result.get("body") or "")
        if not self.accepts_url(href):
            return -1.0

        title_norm = _normalize_text(title)
        reagent_norm = _normalize_text(reagent_name)
        title_tokens = _tokenize(title)
        reagent_tokens = _tokenize(reagent_name)
        shared = _tokenize(title) & _tokenize(reagent_name)
        extracted_cas = _extract_cas(title, body)

        score = 0.0
        if title_norm == reagent_norm:
            score += 6.0
        elif reagent_norm and title_norm.startswith(f"{reagent_norm} "):
            score += 5.0
        elif reagent_tokens and reagent_tokens <= title_tokens:
            score += 2.5
        score += float(len(shared))
        if fallback_cas and extracted_cas == fallback_cas:
            score += 3.0
        elif fallback_cas and extracted_cas:
            score -= 2.5
        elif extracted_cas:
            score += 1.0
        if any(term.lower() in f"{title} {body}".lower() for term in self.brand_terms):
            score += 1.5
        if any(pattern.search(href) for pattern in self.product_patterns):
            score += 1.0
        return score

    def discover(self, reagent_name: str, fallback_record: Mapping[str, Any], *, max_results: int = 8) -> dict[str, Any] | None:
        fallback_cas = str(fallback_record.get("cas_number") or "").strip() or None
        best: dict[str, Any] | None = None

        for query in self.build_queries(reagent_name, fallback_cas, fallback_record=fallback_record):
            try:
                results = _search_supplier_query(query, max_results=max_results)
            except Exception:
                continue
            for result in results:
                href = str(result.get("href") or "").strip()
                if not self.accepts_url(href):
                    continue
                score = self.score_result(reagent_name, fallback_cas, result)
                if score < self.min_score:
                    continue
                product_code = self.extract_product_code(href)
                if self.require_product_code and not product_code:
                    continue
                candidate = {
                    "supplier": self.supplier,
                    "product_url": self.derive_product_url(href),
                    "sds_url": self.derive_sds_url(href),
                    "product_code": product_code,
                    "product_title": _clean_title(str(result.get("title") or reagent_name)),
                    "cas_number": _extract_cas(str(result.get("title") or ""), str(result.get("body") or "")) or fallback_cas,
                    "purity": _extract_purity(f"{str(result.get('title') or '')} {str(result.get('body') or '')}"),
                    "grade": _extract_grade(f"{str(result.get('title') or '')} {str(result.get('body') or '')}"),
                    "capture_confidence": min(0.95, round(score / 12.0, 3)),
                    "evidence_text": f'{self.supplier} search matched "{str(result.get("title") or "").strip()}"',
                    "evidence_url": href,
                    "search_query": query,
                    "search_variant": reagent_name,
                    "search_result_body": str(result.get("body") or ""),
                }
                if _is_nonreagent_catalog_product_title(str(candidate.get("product_title") or "")):
                    continue
                if best is None or candidate["capture_confidence"] > best["capture_confidence"]:
                    best = candidate
            if best and float(best["capture_confidence"]) >= 0.9:
                break
        return best


class SigmaAdapter:
    supplier = "sigma-aldrich"

    def discover(self, reagent_name: str, fallback_record: Mapping[str, Any], *, max_results: int = 8) -> dict[str, Any] | None:
        candidate = discover_sigma_candidate(reagent_name, fallback_record, max_results=max_results)
        if not candidate:
            return None
        if _is_nonreagent_catalog_product_title(str(candidate.get("product_title") or "")):
            return None
        candidate["supplier"] = self.supplier
        return candidate


class TCIAdapter:
    supplier = "tci"

    def __init__(self) -> None:
        self._search = SupplierSearchAdapter(
            supplier="tci",
            domains=("tcichemicals.com",),
            brand_terms=("TCI", "Tokyo Chemical Industry"),
            product_patterns=(re.compile(r"https?://www\.tcichemicals\.com/[A-Z]{2}/en/p/(?P<code>[A-Z0-9-]+)", re.IGNORECASE),),
            aliases={},
            require_product_code=True,
        )

    def generate_name_variants(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        return self._search.generate_name_variants(reagent_name, fallback_record=fallback_record)

    def _browser_search_variants(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        canonical = reagent_name.strip().lower()

        def variant_priority(value: str) -> tuple[int, int, int, int]:
            token_count = len(_tokenize(value))
            compact_length = len(re.sub(r"[^A-Za-z0-9]", "", value))
            is_short_acronym = token_count == 1 and compact_length <= 6
            is_canonical_short = value.strip().lower() == canonical and is_short_acronym
            is_descriptive = token_count > 1 or any(ch in value for ch in (" ", "-", ",", "(", ")")) or len(value) > 8
            return (
                1 if is_short_acronym else 0,
                1 if is_canonical_short else 0,
                0 if is_descriptive else 1,
                -len(value),
            )

        return sorted(self.generate_name_variants(reagent_name, fallback_record=fallback_record), key=variant_priority)[:3]

    def _matches_variant(self, variant: str, title: str, body: str = "") -> bool:
        variant_tokens = _tokenize(variant)
        haystack_tokens = _tokenize(f"{title} {body}")
        if not variant_tokens or not haystack_tokens:
            return False
        return variant_tokens <= haystack_tokens

    def _extract_fisher_partner_product_code(self, url: str) -> str | None:
        match = _FISHER_PRODUCT_CODE_RE.search(url)
        if not match:
            return None
        return match.group("code")

    def _discover_from_category_snippet(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any],
        *,
        max_results: int,
    ) -> dict[str, Any] | None:
        fallback_cas = str(fallback_record.get("cas_number") or "").strip() or None
        best: dict[str, Any] | None = None

        for query in self._search.build_queries(reagent_name, fallback_cas):
            try:
                results = _search_supplier_query(query, max_results=max_results)
            except Exception:
                continue
            for result in results:
                href = str(result.get("href") or "").strip()
                body = str(result.get("body") or "")
                title = _clean_title(str(result.get("title") or reagent_name))
                if not self._search.accepts_url(href):
                    continue
                category_match = _TCI_CATEGORY_RE.search(href)
                code_match = _TCI_PRODUCT_NUMBER_RE.search(f"{title} {body}")
                if category_match is None or code_match is None:
                    continue
                score = self._search.score_result(reagent_name, fallback_cas, result)
                body_tokens = _tokenize(body)
                reagent_tokens = _tokenize(reagent_name)
                if reagent_tokens and reagent_tokens <= body_tokens:
                    score += 3.0
                if score < self._search.min_score:
                    continue
                locale = category_match.group("locale").upper()
                product_code = code_match.group("code").upper()
                candidate = {
                    "supplier": self.supplier,
                    "product_url": f"https://www.tcichemicals.com/{locale}/en/p/{product_code}",
                    "product_code": product_code,
                    "product_title": title,
                    "cas_number": _extract_cas(title, body) or fallback_cas,
                    "purity": _extract_purity(f"{title} {body}"),
                    "grade": _extract_grade(f"{title} {body}"),
                    "capture_confidence": min(0.9, round((score + 1.0) / 12.0, 3)),
                    "evidence_text": f'tci category snippet matched "{str(result.get("title") or "").strip()}"',
                    "evidence_url": href,
                    "search_query": query,
                    "search_variant": reagent_name,
                    "search_result_body": body,
                }
                if best is None or candidate["capture_confidence"] > best["capture_confidence"]:
                    best = candidate
            if best and float(best["capture_confidence"]) >= 0.85:
                break
        return best

    def _discover_from_fisher_partner_search(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        fallback_cas = str(fallback_record.get("cas_number") or "").strip() or None
        best: dict[str, Any] | None = None

        for variant in self._browser_search_variants(reagent_name, fallback_record=fallback_record):
            queries = [variant]
            if fallback_cas:
                queries.append(f"{variant} {fallback_cas}")
            for query in queries:
                try:
                    results = search_fisher_catalog(query)
                except Exception:
                    continue
                for result in results:
                    href = str(result.get("href") or "").strip()
                    title = _clean_title(str(result.get("title") or reagent_name))
                    body = str(result.get("body") or "")
                    combined = f"{title} {body}".lower()
                    if "tci america" not in combined and "tokyo chemical" not in combined:
                        continue
                    if not self._matches_variant(variant, title, body):
                        continue
                    product_code = self._extract_fisher_partner_product_code(href)
                    if not product_code:
                        continue
                    extracted_cas = _extract_cas(title, body)
                    if fallback_cas and extracted_cas and extracted_cas != fallback_cas:
                        continue
                    if not (fallback_cas and extracted_cas == fallback_cas) and not _title_contains_only_supplier_descriptors(variant, title):
                        continue
                    score = self._search.score_result(variant, fallback_cas, {"href": href, "title": title, "body": body})
                    if "tci america" in combined:
                        score += 1.0
                    candidate = {
                        "supplier": self.supplier,
                        "product_url": href,
                        "product_code": product_code,
                        "product_title": title,
                        "cas_number": extracted_cas or fallback_cas,
                        "purity": _extract_purity(f"{title} {body}"),
                        "grade": _extract_grade(f"{title} {body}"),
                        "capture_confidence": min(0.9, round(max(score, 1.0) / 12.0, 3)),
                        "evidence_text": f'Fisher partner search matched "{str(result.get("title") or "").strip()}"',
                        "evidence_url": href,
                        "search_query": f"fisher-partner-search:{query}",
                        "search_variant": variant,
                        "search_result_body": body,
                    }
                    enriched = enrich_fisher_candidate(candidate)
                    if best is None or float(enriched.get("capture_confidence") or 0.0) > float(best.get("capture_confidence") or 0.0):
                        best = enriched
                if best and float(best.get("capture_confidence") or 0.0) >= 0.82:
                    return best
        return best

    def _discover_from_browser_site_search(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any],
        *,
        max_results: int,
    ) -> dict[str, Any] | None:
        fallback_cas = str(fallback_record.get("cas_number") or "").strip() or None
        best: dict[str, Any] | None = None

        for variant in self._browser_search_variants(reagent_name, fallback_record=fallback_record):
            try:
                results = search_tci_catalog(variant, max_results=max_results)
            except Exception:
                continue
            for result in results:
                href = str(result.get("href") or "").strip()
                if not href:
                    continue
                seed_candidate = {
                    "supplier": self.supplier,
                    "product_url": href,
                    "search_query": f"tci-browser-search:{variant}",
                    "search_variant": variant,
                    "evidence_text": f'TCI browser search matched "{str(result.get("text") or "").strip()}"',
                    "evidence_url": str(result.get("search_url") or href),
                }
                enriched = enrich_tci_candidate(seed_candidate)
                product_title = str(enriched.get("product_title") or "").strip()
                product_code = str(enriched.get("product_code") or "").strip()
                extracted_cas = str(enriched.get("cas_number") or "").strip() or None
                if not product_title or not product_code:
                    continue
                if fallback_cas and extracted_cas and extracted_cas != fallback_cas:
                    continue
                if not (fallback_cas and extracted_cas == fallback_cas) and not _title_contains_only_supplier_descriptors(
                    variant,
                    product_title,
                ):
                    continue
                synthetic_result = {
                    "href": href,
                    "title": product_title,
                    "body": " ".join(
                        part
                        for part in (
                            str(result.get("text") or "").strip(),
                            extracted_cas or "",
                            product_code,
                        )
                        if part
                    ),
                }
                score = self._search.score_result(variant, fallback_cas, synthetic_result)
                if fallback_cas and extracted_cas == fallback_cas:
                    score += 2.0
                if self._matches_variant(variant, product_title, str(result.get("text") or "")):
                    score += 1.0
                enriched["capture_confidence"] = min(0.94, round(max(score, 1.0) / 12.0, 3))
                if best is None or float(enriched.get("capture_confidence") or 0.0) > float(best.get("capture_confidence") or 0.0):
                    best = enriched
            if best and float(best.get("capture_confidence") or 0.0) >= 0.82:
                return best
        return best

    def discover(self, reagent_name: str, fallback_record: Mapping[str, Any], *, max_results: int = 8) -> dict[str, Any] | None:
        candidate = self._discover_from_fisher_partner_search(reagent_name, fallback_record)
        if not candidate:
            candidate = self._discover_from_browser_site_search(reagent_name, fallback_record, max_results=max_results)
        use_slow_search_fallbacks = not browser_fetch_available()
        if not candidate and use_slow_search_fallbacks:
            candidate = self._search.discover(reagent_name, fallback_record, max_results=max_results)
        if not candidate and use_slow_search_fallbacks:
            candidate = self._discover_from_category_snippet(reagent_name, fallback_record, max_results=max_results)
        if not candidate:
            return None
        product_url = str(candidate.get("product_url") or "")
        final_candidate = candidate if "fishersci.com" in product_url else enrich_tci_candidate(candidate)
        if _is_nonreagent_catalog_product_title(str(final_candidate.get("product_title") or "")):
            return None
        return final_candidate


class FisherHostedBrandAdapter:
    _detail_keys = (
        "package_sizes",
        "offers",
        "purity",
        "grade",
        "signal_word",
        "flash_point_c",
        "boiling_point_c",
        "density_g_ml",
        "physical_form",
        "handling_notes",
    )

    def __init__(
        self,
        *,
        supplier: str,
        brand_terms: tuple[str, ...],
        title_markers: tuple[str, ...],
        code_prefixes: tuple[str, ...] = (),
        aliases: dict[str, tuple[str, ...]] | None = None,
        use_web_fallback: bool = False,
    ) -> None:
        self.supplier = supplier
        self._title_markers = tuple(marker.lower() for marker in title_markers)
        self._brand_prefixes = tuple(term.lower() for term in brand_terms)
        self._code_prefixes = tuple(prefix.lower() for prefix in code_prefixes)
        self._use_web_fallback = use_web_fallback
        self._search = SupplierSearchAdapter(
            supplier=self.supplier,
            domains=("fishersci.com",),
            brand_terms=brand_terms,
            product_patterns=(
                re.compile(r"https?://www\.fishersci\.com/shop/products/[^/?#]+/(?P<code>[^/?#]+)", re.IGNORECASE),
                re.compile(r"https?://www\.fishersci\.com/shop/products/(?P<code>[^/?#]+)", re.IGNORECASE),
            ),
            aliases=aliases or {},
            require_product_code=True,
        )

    def generate_name_variants(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        return self._search.generate_name_variants(reagent_name, fallback_record=fallback_record)

    def _matches_variant(self, variant: str, title: str) -> bool:
        variant_norm = _normalize_text(variant)
        title_norm = _normalize_text(title)
        if not variant_norm or not title_norm:
            return False
        candidate_titles = [title_norm]
        for marker in (*self._title_markers, *self._brand_prefixes):
            marker_norm = _normalize_text(marker)
            prefix = f"{marker_norm} "
            if title_norm.startswith(prefix):
                candidate_titles.append(title_norm[len(prefix) :].strip())
        variant_tokens = _tokenize(variant)
        if not variant_tokens:
            return False
        if len(variant_tokens) == 1:
            token = next(iter(variant_tokens))
            if any(candidate == token or candidate.startswith(f"{token} ") for candidate in candidate_titles):
                return True
            return any(
                variant_tokens <= _tokenize(candidate) and _title_contains_only_supplier_descriptors(variant, candidate)
                for candidate in candidate_titles
            )
        if any(candidate == variant_norm or candidate.startswith(f"{variant_norm} ") for candidate in candidate_titles):
            return True
        return any(
            variant_tokens <= _tokenize(candidate) and _title_contains_only_supplier_descriptors(variant, candidate)
            for candidate in candidate_titles
        )

    def _matches_brand(self, title: str, product_code: str | None) -> bool:
        title_lower = title.lower()
        if any(marker in title_lower for marker in self._title_markers):
            return True
        normalized_code = (product_code or "").replace("-", "").lower()
        return any(normalized_code.startswith(prefix) for prefix in self._code_prefixes)

    def _discover_from_fisher_search(self, reagent_name: str, fallback_record: Mapping[str, Any]) -> dict[str, Any] | None:
        fallback_cas = str(fallback_record.get("cas_number") or "").strip() or None
        best: dict[str, Any] | None = None

        for variant in self.generate_name_variants(reagent_name, fallback_record=fallback_record):
            queries = [variant]
            if fallback_cas:
                queries.append(f"{variant} {fallback_cas}")
            for query in queries:
                try:
                    results = search_fisher_catalog(query)
                except Exception:
                    continue
                for result in results:
                    score = self._search.score_result(variant, fallback_cas, result)
                    if score < self._search.min_score:
                        continue
                    href = str(result.get("href") or "").strip()
                    product_code = self._search.extract_product_code(href)
                    if self._search.require_product_code and not product_code:
                        continue
                    title = _clean_title(str(result.get("title") or reagent_name))
                    if not self._matches_brand(title, product_code):
                        continue
                    if not self._matches_variant(variant, title):
                        continue
                    candidate = {
                        "supplier": self.supplier,
                        "product_url": self._search.derive_product_url(href),
                        "sds_url": self._search.derive_sds_url(href),
                        "product_code": product_code,
                        "product_title": title,
                        "cas_number": _extract_cas(str(result.get("title") or ""), str(result.get("body") or "")) or fallback_cas,
                        "purity": _extract_purity(str(result.get("title") or "")),
                        "grade": _extract_grade(str(result.get("title") or "")),
                        "capture_confidence": min(0.95, round(score / 12.0, 3)),
                        "evidence_text": f'Fisher direct search matched "{str(result.get("title") or "").strip()}"',
                        "evidence_url": href,
                        "search_query": f"fisher-search:{query}",
                        "search_variant": variant,
                    }
                    if best is None or candidate["capture_confidence"] > best["capture_confidence"]:
                        best = candidate
                if best and float(best["capture_confidence"]) >= 0.9:
                    return best
        return best

    def discover(self, reagent_name: str, fallback_record: Mapping[str, Any], *, max_results: int = 8) -> dict[str, Any] | None:
        candidate = self._discover_from_fisher_search(reagent_name, fallback_record)
        if not candidate and self._use_web_fallback:
            candidate = self._search.discover(reagent_name, fallback_record, max_results=max_results)
        if not candidate:
            return None
        if not self._matches_brand(str(candidate.get("product_title") or ""), str(candidate.get("product_code") or "")):
            return None
        if not self._matches_variant(
            str(candidate.get("search_variant") or reagent_name),
            str(candidate.get("product_title") or ""),
        ):
            return None
        enriched = enrich_fisher_candidate(candidate)
        variant_name = str(candidate.get("search_variant") or reagent_name or "").strip()
        product_title = str(enriched.get("product_title") or candidate.get("product_title") or "").strip()
        if _is_nonreagent_catalog_product_title(product_title):
            return None
        if _introduces_forbidden_specific_variant(variant_name, product_title):
            return None
        if not _matches_elemental_metal_query(variant_name, product_title):
            return None
        if not _title_contains_only_supplier_descriptors(variant_name, product_title):
            return None
        candidate_cas = str(enriched.get("cas_number") or candidate.get("cas_number") or "").strip()
        fallback_cas = str(fallback_record.get("cas_number") or "").strip()
        if fallback_cas and candidate_cas and candidate_cas != fallback_cas:
            if not _title_allows_supplier_cas_variant(variant_name, product_title):
                return None
            review_reasons = [
                f"supplier CAS differs from fallback record ({candidate_cas} vs {fallback_cas})"
            ]
            enriched["review_reasons"] = _dedupe_preserve_order(
                [*review_reasons, *([str(reason) for reason in enriched.get("review_reasons", [])] if isinstance(enriched.get("review_reasons"), list) else [])]
            )
            enriched["needs_review"] = True
        if not any(enriched.get(key) not in (None, "", [], {}) for key in self._detail_keys):
            return None
        return enriched


class FisherAdapter(FisherHostedBrandAdapter):
    _rejected_markers = ("tci america", "acroseal", "acros", "alfa aesar")
    _accepted_markers = ("fisher chemical", "fisher scientific", "thermo scientific", "thermo scientific chemicals")

    def __init__(self) -> None:
        super().__init__(
            supplier="fisher-scientific",
            brand_terms=("Fisher Scientific", "Fisher Chemical"),
            title_markers=("fisher chemical", "fisher scientific"),
        )

    def _matches_brand(self, title: str, product_code: str | None) -> bool:
        title_lower = title.lower()
        if any(marker in title_lower for marker in self._rejected_markers):
            return False
        if any(marker in title_lower for marker in self._accepted_markers):
            return True
        return True


def build_search_supplier_record(
    fallback_record: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> dict[str, Any]:
    record = dict(fallback_record)
    resolved_purity = _resolve_record_purity(candidate, _resolve_candidate_purity(candidate))
    resolved_density = _resolve_candidate_density(fallback_record, candidate)
    structured_fields = _extract_structured_title_fields(candidate)
    record["supplier"] = str(candidate.get("supplier") or record.get("supplier") or "").strip()
    record["commercially_available"] = True
    for key in (
        "product_title",
        "product_code",
        "product_url",
        "sds_url",
        "purity",
        "grade",
        "package_sizes",
        "offers",
        "supplier_sku_variants",
        "unit_price",
        "currency",
        "ghs_hazard_codes",
        "signal_word",
        "synonyms",
        "molecular_formula",
        "molecular_weight",
        "reaxys_registry_number",
        "pubchem_substance_id",
        "mdl_number",
        "product_documents",
        "product_categories",
        "flash_point_c",
        "boiling_point_c",
        "density_g_ml",
        "physical_form",
        "storage_class",
        "storage_temp",
        "condition_to_avoid",
        "transport_un_number",
        "transport_hazard_class",
        "transport_hazard_name",
        "transport_packing_group",
        "transport_shipping_name",
        "hs_number",
        "handling_notes",
        "active_metal",
        "metal_content_percent",
        "purity_basis",
        "support_material",
        "supported_catalyst",
    ):
        if key == "purity":
            value = resolved_purity
        elif key == "density_g_ml":
            value = resolved_density
        else:
            value = candidate.get(key)
            if value in (None, "", [], {}):
                value = structured_fields.get(key)
        if value not in (None, "", [], {}):
            record[key] = value
    if candidate.get("cas_number"):
        record["cas_number"] = candidate["cas_number"]
    record["capture_confidence"] = candidate.get("capture_confidence")
    record["evidence_text"] = candidate.get("evidence_text")
    record["evidence_url"] = candidate.get("evidence_url")
    record["supplier_search_query"] = candidate.get("search_query")
    record["supplier_search_variant"] = candidate.get("search_variant")
    detailed_keys = (
        "package_sizes",
        "offers",
        "supplier_sku_variants",
        "unit_price",
        "ghs_hazard_codes",
        "signal_word",
        "synonyms",
        "molecular_formula",
        "molecular_weight",
        "reaxys_registry_number",
        "pubchem_substance_id",
        "mdl_number",
        "product_documents",
        "product_categories",
        "flash_point_c",
        "boiling_point_c",
        "density_g_ml",
        "physical_form",
        "storage_class",
        "storage_temp",
        "condition_to_avoid",
        "transport_un_number",
        "transport_hazard_class",
        "transport_hazard_name",
        "transport_packing_group",
        "transport_shipping_name",
        "hs_number",
        "handling_notes",
    )
    method_suffix = "page-extraction + pubchem-fallback" if any(candidate.get(key) not in (None, "", [], {}) for key in detailed_keys) else "search-discovery + pubchem-fallback"
    record["source_capture_method"] = f'{record["supplier"]}-{method_suffix}'
    return apply_supplier_quality_review(record)


TCI_ADAPTER = TCIAdapter()

ALFA_AESAR_ADAPTER = FisherHostedBrandAdapter(
    supplier="alfa-aesar",
    brand_terms=("Alfa Aesar", "Thermo Scientific Chemicals"),
    title_markers=("alfa aesar",),
    code_prefixes=("AA", "AAJ", "AAL"),
)

FISHER_ADAPTER = FisherAdapter()

MILLIPORE_ADAPTER = SupplierSearchAdapter(
    supplier="merck-millipore",
    domains=("sigmaaldrich.com", "merckmillipore.com"),
    brand_terms=("Millipore", "Merck Millipore"),
    product_patterns=(
        re.compile(r"https?://(?:www|b2b)\.sigmaaldrich\.com/[A-Z]{2}/en/product/(?P<brand>[^/]+)/(?P<code>[^/?#]+)", re.IGNORECASE),
        re.compile(r"https?://(?:www|b2b)\.sigmaaldrich\.com/[A-Z]{2}/en/substance/(?P<code>[^/?#]+)", re.IGNORECASE),
    ),
    min_score=5.0,
)

ACROS_ADAPTER = FisherHostedBrandAdapter(
    supplier="acros-organics",
    brand_terms=("Acros Organics", "AcroSeal", "Thermo Scientific Chemicals"),
    title_markers=("acroseal", "acros"),
    code_prefixes=("AC",),
)

SUPPLIER_ADAPTERS: dict[str, object] = {
    "sigma-aldrich": SigmaAdapter(),
    "sigma": SigmaAdapter(),
    "tci": TCI_ADAPTER,
    "alfa-aesar": ALFA_AESAR_ADAPTER,
    "alfa": ALFA_AESAR_ADAPTER,
    "fisher-scientific": FISHER_ADAPTER,
    "fisher": FISHER_ADAPTER,
    "merck-millipore": MILLIPORE_ADAPTER,
    "millipore": MILLIPORE_ADAPTER,
    "acros-organics": ACROS_ADAPTER,
    "acros": ACROS_ADAPTER,
}


def get_supplier_adapter(name: str) -> object:
    key = name.strip().lower()
    if key not in SUPPLIER_ADAPTERS:
        raise KeyError(f"Unknown supplier adapter: {name}")
    return SUPPLIER_ADAPTERS[key]


def get_supplier_canonical_name(name: str) -> str:
    adapter = get_supplier_adapter(name)
    return str(getattr(adapter, "supplier", name)).strip().lower()


def generate_supplier_name_variants(
    supplier: str,
    reagent_name: str,
    fallback_record: Mapping[str, Any] | None = None,
) -> list[str]:
    adapter = get_supplier_adapter(supplier)
    if hasattr(adapter, "generate_name_variants"):
        return list(adapter.generate_name_variants(reagent_name, fallback_record=fallback_record))
    if get_supplier_canonical_name(supplier) == "sigma-aldrich":
        from chemconsensus.tools.sigma_enrichment import _generate_name_variants

        return list(_generate_name_variants(reagent_name, fallback_record=fallback_record))
    return [reagent_name.strip()]


def load_fallback_supplier_index(base_dir: str | Path) -> dict[str, dict[str, Any]]:
    records_by_slug: dict[str, dict[str, Any]] = {}
    records_by_cas: dict[str, dict[str, Any]] = {}
    directory = Path(base_dir)
    if not directory.exists():
        return {"by_slug": records_by_slug, "by_cas": records_by_cas}

    for path in sorted(directory.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        name = str(record.get("name") or path.stem).strip()
        records_by_slug[path.stem] = record
        records_by_slug[slugify_record_name(name, fallback=path.stem)] = record
        cas_number = str(record.get("cas_number") or "").strip()
        if cas_number:
            records_by_cas[cas_number] = record
    return {"by_slug": records_by_slug, "by_cas": records_by_cas}


def resolve_fallback_supplier_record(
    fallback_index: Mapping[str, Mapping[str, Any]],
    record: Mapping[str, Any],
) -> dict[str, Any] | None:
    by_slug = fallback_index.get("by_slug", {})
    by_cas = fallback_index.get("by_cas", {})

    for value in (record.get("query_name"), record.get("name")):
        if value in (None, ""):
            continue
        slug = slugify_record_name(str(value))
        matched = by_slug.get(slug)
        if matched:
            return dict(matched)

    cas_number = str(record.get("cas_number") or "").strip()
    if cas_number and cas_number in by_cas:
        return dict(by_cas[cas_number])
    return None


def merge_supplier_import_record(
    fallback_record: Mapping[str, Any],
    supplier_record: Mapping[str, Any],
    *,
    supplier: str | None = None,
) -> dict[str, Any]:
    supplier_name = str(supplier or supplier_record.get("supplier") or fallback_record.get("supplier") or "").strip().lower()
    merged = dict(fallback_record)
    resolved_purity = _resolve_candidate_purity(supplier_record)
    resolved_density = _resolve_candidate_density(fallback_record, supplier_record)
    structured_fields = _extract_structured_title_fields(supplier_record)
    merged["supplier"] = supplier_name or str(merged.get("supplier") or "").strip().lower()
    merged["commercially_available"] = True

    candidate_fields = (
        "query_name",
        "capture_status",
        "product_title",
        "product_code",
        "package_sizes",
        "offers",
        "purity",
        "grade",
        "unit_price",
        "currency",
        "product_url",
        "sds_url",
        "ghs_hazard_codes",
        "signal_word",
        "synonyms",
        "molecular_formula",
        "molecular_weight",
        "reaxys_registry_number",
        "pubchem_substance_id",
        "mdl_number",
        "product_documents",
        "product_categories",
        "flash_point_c",
        "boiling_point_c",
        "density_g_ml",
        "physical_form",
        "ld50_oral_rat_mg_kg",
        "storage_class",
        "storage_temp",
        "condition_to_avoid",
        "transport_un_number",
        "transport_hazard_class",
        "transport_hazard_name",
        "transport_packing_group",
        "transport_shipping_name",
        "hs_number",
        "handling_notes",
        "active_metal",
        "metal_content_percent",
        "purity_basis",
        "support_material",
        "supported_catalyst",
        "exposure_limits",
        "review_reasons",
        "needs_review",
        "capture_confidence",
        "evidence_text",
        "evidence_url",
        "captured_at",
        "source_capture_method",
    )
    for key in candidate_fields:
        if key == "purity":
            value = resolved_purity
        elif key == "density_g_ml":
            value = resolved_density
        else:
            value = supplier_record.get(key)
            if value in (None, "", [], {}):
                value = structured_fields.get(key)
        if value not in (None, "", [], {}):
            merged[key] = deepcopy(value)

    cas_number = supplier_record.get("cas_number")
    if cas_number not in (None, ""):
        merged["cas_number"] = cas_number

    search_query = supplier_record.get("supplier_search_query") or supplier_record.get("search_query")
    search_variant = supplier_record.get("supplier_search_variant") or supplier_record.get("search_variant")
    if search_query not in (None, ""):
        merged["supplier_search_query"] = search_query
    if search_variant not in (None, ""):
        merged["supplier_search_variant"] = search_variant

    if "source_capture_method" not in merged:
        method_supplier = merged["supplier"] or supplier_name or "supplier"
        merged["source_capture_method"] = f"{method_supplier}-manual-import + pubchem-fallback"

    return apply_supplier_quality_review(merged)


def discover_supplier_candidate(
    supplier: str,
    reagent_name: str,
    fallback_record: Mapping[str, Any],
    *,
    max_results: int = 8,
) -> dict[str, Any] | None:
    adapter = get_supplier_adapter(supplier)
    candidate = adapter.discover(reagent_name, fallback_record, max_results=max_results)
    return validate_supplier_candidate(supplier, reagent_name, fallback_record, candidate)


def validate_supplier_candidate(
    supplier: str,
    reagent_name: str,
    fallback_record: Mapping[str, Any],
    candidate: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(candidate, Mapping):
        return None
    product_title = str(candidate.get("product_title") or "").strip()
    variant_name = str(candidate.get("search_variant") or reagent_name or "").strip()
    if product_title and _is_nonreagent_catalog_product_title(product_title):
        return None
    if product_title and _introduces_forbidden_specific_variant(variant_name, product_title):
        return None
    if product_title and not _matches_elemental_metal_query(variant_name, product_title):
        return None
    fallback_cas = str(fallback_record.get("cas_number") or "").strip()
    candidate_cas = str(candidate.get("cas_number") or "").strip()
    variant_tokens = _tokenize(variant_name)
    title_tokens = _tokenize(product_title)
    if (
        product_title
        and variant_tokens
        and variant_tokens <= title_tokens
        and not (fallback_cas and candidate_cas and candidate_cas == fallback_cas)
    ):
        if not _title_contains_only_supplier_descriptors(variant_name, product_title):
            return None
    if product_title and fallback_cas and candidate_cas and candidate_cas != fallback_cas:
        if not _title_allows_supplier_cas_variant(variant_name, product_title):
            return None
    return dict(candidate)


def refresh_supplier_candidate_from_existing_record(
    supplier: str,
    supplier_record: Mapping[str, Any],
) -> dict[str, Any] | None:
    canonical = get_supplier_canonical_name(supplier)
    product_url = str(supplier_record.get("product_url") or "").strip()
    if not product_url:
        return None

    candidate = {
        "supplier": canonical,
        "product_url": product_url,
    }
    for key in (
        "name",
        "query_name",
        "product_code",
        "product_title",
        "cas_number",
        "search_query",
        "search_variant",
        "supplier_search_query",
        "supplier_search_variant",
    ):
        value = supplier_record.get(key)
        if value not in (None, "", [], {}):
            candidate[key] = deepcopy(value)

    if canonical in {"fisher-scientific", "acros-organics", "alfa-aesar"}:
        refreshed = enrich_fisher_candidate(candidate)
    elif canonical == "tci":
        refreshed = enrich_tci_candidate(candidate)
    elif canonical == "sigma-aldrich":
        from chemconsensus.tools.sigma_enrichment import _cached_sigma_product_details

        details = _cached_sigma_product_details(product_url)
        if not details:
            return None
        refreshed = dict(candidate)
        refreshed.update({key: value for key, value in details.items() if value not in (None, "", [], {})})
    else:
        return None

    if refreshed == candidate:
        return None
    fallback_record = {
        "name": supplier_record.get("query_name") or supplier_record.get("name"),
        "cas_number": supplier_record.get("cas_number"),
    }
    return validate_supplier_candidate(
        supplier,
        str(fallback_record.get("name") or supplier_record.get("name") or ""),
        fallback_record,
        refreshed,
    )


# ── Adapter registration helper ─────────────────────────────────


def register_supplier_adapter(name: str, adapter: object) -> None:
    """Register a custom supplier adapter at runtime.

    The adapter must satisfy ``SupplierAdapterProtocol`` — i.e., have a
    ``supplier`` attribute and ``discover``, ``generate_name_variants``,
    and ``accepts_url`` methods.

    Example::

        adapter = ExampleCustomAdapter()
        register_supplier_adapter("my-supplier", adapter)
        register_supplier_adapter("my", adapter)  # short alias
    """
    if not isinstance(adapter, SupplierAdapterProtocol):
        raise TypeError(
            f"Adapter must implement SupplierAdapterProtocol. "
            f"Missing methods or attributes on {type(adapter).__name__}."
        )
    SUPPLIER_ADAPTERS[name.strip().lower()] = adapter


# ── Example custom adapter (template for user extension) ─────────


class ExampleCustomAdapter:
    """Template adapter for adding a new chemical supplier.

    Copy this class and modify it to support your supplier.  Then
    register it with ``register_supplier_adapter()``.

    Minimum required:
      1. Set ``supplier`` to your supplier's canonical name.
      2. Set ``domains`` to the supplier's website domain(s).
      3. Implement ``discover()`` to search and return a product URL.
      4. Implement ``generate_name_variants()`` for name alternatives.
      5. Implement ``accepts_url()`` to identify your supplier's URLs.

    Optional:
      6. Implement ``fetch_html(product_url)`` for custom HTML fetching.
      7. Implement ``parse_html(html_content, *, product_url)`` for
         HTML → JSON extraction.
      The pipeline auto-detects these methods via ``hasattr`` — no need
      to edit ``supplier_pipeline.py``.

    Usage::

        from chemconsensus.tools.supplier_adapters import (
            ExampleCustomAdapter,
            register_supplier_adapter,
        )

        class MyLabSupplier(ExampleCustomAdapter):
            supplier = "my-lab-supplier"
            domains = ("mylabsupplier.com",)

            def discover(self, reagent_name, fallback_record, *, max_results=8):
                # Your search logic here.
                ...

        register_supplier_adapter("my-lab-supplier", MyLabSupplier())
    """

    supplier: str = "example-supplier"
    domains: tuple[str, ...] = ("example-supplier.com",)

    def discover(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any],
        *,
        max_results: int = 8,
    ) -> dict[str, Any] | None:
        """Search the supplier catalog for the reagent.

        Replace this with your actual search logic (HTTP request,
        Playwright scraping, API call, etc.).
        """
        # Example: return None to indicate the reagent was not found.
        # In a real implementation, you would:
        # 1. Build a search query from reagent_name
        # 2. Send an HTTP request to the supplier's search endpoint
        # 3. Parse the response and extract the product URL
        # 4. Return a candidate dict
        return None

    def generate_name_variants(
        self,
        reagent_name: str,
        fallback_record: Mapping[str, Any] | None = None,
    ) -> list[str]:
        """Return alternative names that may match the supplier's catalog."""
        return [reagent_name.strip()]

    def accepts_url(self, url: str) -> bool:
        """Return True if the URL belongs to this supplier."""
        lowered = url.lower()
        return any(domain in lowered for domain in self.domains)

    def fetch_html(self, product_url: str) -> str | None:
        """Fetch raw HTML from a product page URL.

        Optional: if not implemented (returns None), the pipeline falls
        back to its built-in fetch logic.
        """
        return None

    def parse_html(self, html_content: str, *, product_url: str) -> dict[str, Any]:
        """Parse raw HTML into a structured record dict.

        Optional: if not implemented (returns empty dict), the pipeline
        falls back to its built-in parse logic.
        """
        return {}


# ── Dynamic Skills / Plugin Loader ───────────────────────────────

try:
    from chemconsensus.skills.loader import load_crawler_plugins
    load_crawler_plugins()
except ImportError as exc:
    import logging
    logging.getLogger(__name__).debug(f"Failed to load dynamic crawler plugins: {exc}")

