#!/usr/bin/env python3
"""Does every citation exist, and do we cite it by its real title?

Written after an audit of `paper/references.bib` found entries with no author
list and titles paraphrased rather than copied from the publication record. For
example, `refusalbench` was cited as "RefusalBench: over-refusal in computational
biology" although its title is "RefusalBench: Why Refusal Rate Misranks Frontier
LLMs on Biological Research Prompts".

Every entry turned out to be a real paper, so this is not a hallucination
check that failed to fire; it is a check that a citation a reviewer looks up
resolves to the thing we said it was. A paraphrased title is not a small thing
in a submission: it is uncheckable, and it reads as a fabricated reference even
when the underlying work is real.

    python scripts/verify_references.py             # check, exit 1 on mismatch
    python scripts/verify_references.py --emit      # print corrected BibTeX

arXiv entries are checked automatically. A non-arXiv entry passes only when its
manual source URL is explicitly recorded below; any other entry without an
`eprint` fails instead of looking like an automatically verified citation.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
BIB = PROJECT / "paper" / "references.bib"
NS = {"a": "http://www.w3.org/2005/Atom"}
ENTRY = re.compile(r"@(\w+)\s*\{\s*([^,]+),(.*?)\n\}", re.S)
FIELD = re.compile(r"(\w+)\s*=\s*\{(.*?)\}\s*,?\s*(?=\n\s*\w+\s*=|\n?\Z)", re.S)
# arXiv ids appear as eprint = {...}, or embedded in a journal/note string.
EPRINT = re.compile(r"(?:arXiv:)?(\d{4}\.\d{4,5})")
MANUAL_SOURCES = {
    "consensagent": {
        "url": "https://aclanthology.org/2025.findings-acl.1141/",
        "checked_on": "2026-09-09",
    },
}


def norm(text: str) -> str:
    """Compare titles on words, not on braces, case or LaTeX escaping."""
    text = re.sub(r"\\[a-zA-Z]+|[{}$\\]", "", text or "")
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(text.split())


def surname(name: str) -> str:
    """Last name, stripped of BibTeX braces and accents, for comparison only."""
    name = " ".join(name.split())
    base = name.split(",")[0] if "," in name else (name.split() or [""])[-1]
    base = re.sub(r"[{}\\'\"^`~]", "", base)
    return unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode().lower()


def surnames(field: str) -> list[str]:
    return [surname(part) for part in field.split(" and ") if part.strip()]


def parse(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8")
    out = []
    for kind, key, body in ENTRY.findall(raw):
        fields = {name.lower(): " ".join(value.split())
                  for name, value in FIELD.findall(body)}
        blob = " ".join(fields.get(k, "") for k in ("eprint", "journal", "note", "url"))
        found = EPRINT.search(blob)
        out.append({"kind": kind, "key": key.strip(), "fields": fields,
                    "eprint": found.group(1) if found else None})
    return out


class ArxivUnavailable(RuntimeError):
    pass


def fetch_many(arxiv_ids: list[str], retries: int = 3) -> dict[str, dict]:
    """Fetch all arXiv metadata in one request.

    A transient API failure is different from a successful feed that omits an
    identifier.  The former makes verification unavailable; only the latter
    supports reporting a missing paper.
    """
    query = urllib.parse.urlencode({
        "id_list": ",".join(arxiv_ids),
        "max_results": str(len(arxiv_ids)),
    })
    url = f"https://export.arxiv.org/api/query?{query}"
    last_error = "unknown error"
    for attempt in range(retries):
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "ChemTriage reference verifier (github.com/AI4QC/ChemTriage)"},
            )
            with urllib.request.urlopen(request, timeout=60) as handle:
                root = ET.fromstring(handle.read())
        except (urllib.error.URLError, ET.ParseError, TimeoutError) as exc:
            last_error = str(exc)
            time.sleep(2 * (attempt + 1))
            continue
        clean = lambda s: " ".join((s or "").split())
        found: dict[str, dict] = {}
        for entry in root.findall("a:entry", NS):
            title = clean(entry.findtext("a:title", "", NS))
            raw_id = entry.findtext("a:id", "", NS)
            match = re.search(r"/(\d{4}\.\d{4,5})(?:v\d+)?$", raw_id)
            if not match or not title:
                continue
            found[match.group(1)] = {
                "title": title,
                "authors": [clean(a.findtext("a:name", "", NS))
                            for a in entry.findall("a:author", NS)],
                "year": (entry.findtext("a:published", "", NS) or "")[:4],
                "comment": clean(entry.findtext(
                    "{http://arxiv.org/schemas/atom}comment", "", NS
                )),
            }
        return found
    raise ArxivUnavailable(last_error)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bib", type=Path, default=BIB)
    parser.add_argument("--min-ratio", type=float, default=0.75,
                        help="标题相似度低于它就算引错了题目")
    parser.add_argument("--emit", action="store_true",
                        help="按 arXiv 的真实元数据打印修正后的条目")
    args = parser.parse_args()

    bib = args.bib.resolve()
    entries = parse(bib)
    try:
        display_path = bib.relative_to(PROJECT)
    except ValueError:
        display_path = bib
    print(f"{display_path}：{len(entries)} 条\n")

    arxiv_ids = sorted({item["eprint"] for item in entries if item["eprint"]})
    try:
        metadata = fetch_many(arxiv_ids)
    except ArxivUnavailable as exc:
        print(f"arXiv 元数据服务暂时不可用：{exc}", file=sys.stderr)
        return 2

    bad_title, missing, no_author, unverifiable = [], [], [], []
    manual: list[tuple[str, str]] = []
    bad_author: list[tuple[str, str, str]] = []
    emitted = []
    for item in entries:
        key, fields = item["key"], item["fields"]
        if not item["eprint"]:
            recorded = MANUAL_SOURCES.get(key)
            source_url = fields.get("url", "").rstrip("/")
            if recorded and source_url == recorded["url"].rstrip("/"):
                manual.append((key, recorded["checked_on"]))
                print(f"  ~  {key:24} 非 arXiv；已记录人工来源核对")
                continue
            unverifiable.append(key)
            print(f"  ?  {key:24} 没有 eprint，也没有登记人工核对来源")
            continue
        meta = metadata.get(item["eprint"])
        if meta is None:
            missing.append(key)
            print(f"  ✗  {key:24} arXiv {item['eprint']} 查不到")
            continue
        ratio = difflib.SequenceMatcher(
            None, norm(fields.get("title", "")), norm(meta["title"])).ratio()
        flag = "✓"
        if ratio < args.min_ratio:
            bad_title.append((key, fields.get("title", ""), meta["title"]))
            flag = "✗"
        # Authors are checked, not just presence. A title-only gate passed a
        # first attempt at repairing this file in which nine of thirteen author
        # lists had been typed from memory and were wholly invented -- the
        # titles were right, so nothing fired. Plausible names are the easiest
        # thing to make up and the hardest to notice.
        if not fields.get("author"):
            no_author.append(key)
            flag = "!" if flag == "✓" else flag
        elif surnames(fields["author"]) != [surname(a) for a in meta["authors"]]:
            bad_author.append((key, fields["author"], ", ".join(meta["authors"])))
            flag = "✗"
        print(f"  {flag}  {key:24} {ratio:.2f}  {meta['title'][:64]}")
        emitted.append((item, meta))

    print()
    if bad_title:
        print("标题和 arXiv 上的不一致（改写过的题目查无此文，审稿人会当成编造的引用）：")
        for key, ours, theirs in bad_title:
            print(f"  {key}\n    我们写的：{ours}\n    实际题目：{theirs}")
    if bad_author:
        print("作者和 arXiv 上的对不上（署名写错等于引用了另一篇文章）：")
        for key, ours, theirs in bad_author:
            print(f"  {key}\n    我们写的：{ours[:100]}\n    实际作者：{theirs[:100]}")
    if no_author:
        print(f"\n缺作者字段 {len(no_author)} 条：{', '.join(no_author)}")
    if unverifiable:
        print(f"\n没有核对来源 {len(unverifiable)} 条：{', '.join(unverifiable)}")
    if manual:
        recorded = ", ".join(f"{key} ({date})" for key, date in manual)
        print(f"\n非 arXiv 人工来源记录 {len(manual)} 条：{recorded}")

    if args.emit:
        print("\n" + "=" * 70 + "\n按 arXiv 元数据生成：\n")
        for item, meta in emitted:
            authors = " and ".join(meta["authors"])
            note = item["fields"].get("note", "")
            venue = ""
            # The comment field is where arXiv records acceptance; preferring it
            # over "arXiv preprint" keeps us from citing a published paper as a
            # preprint, which is the other half of citing something wrongly.
            # Stop at the first comma as well as the first period: OR-Bench's
            # comment reads "Accepted to ICML 2025, we thank everyone for their
            # valuable suggestions and feedback!", and the thank-you is not a
            # venue.
            found = re.search(r"Accepted (?:at|to|by) (?:the )?([^.;,]+)",
                              meta["comment"] or "")
            if found:
                venue = found.group(1).strip()
            print(f"@{item['kind']}{{{item['key']},")
            print(f"  title   = {{{meta['title']}}},")
            print(f"  author  = {{{authors}}},")
            print(f"  year    = {{{meta['year']}}},")
            print(f"  eprint  = {{{item['eprint']}}},")
            print(f"  archivePrefix = {{arXiv}},")
            if venue:
                field = "booktitle" if item["kind"] == "inproceedings" else "journal"
                print(f"  {field} = {{{venue}}},")
            if note:
                print(f"  note    = {{{note}}},")
            print("}\n")

    problems = (
        len(bad_title)
        + len(missing)
        + len(bad_author)
        + len(no_author)
        + len(unverifiable)
    )
    if problems:
        print(f"\nFAIL —— {problems} 条引用和实际文献对不上")
        return 1
    verified = len(entries) - len(manual)
    if manual:
        print(
            f"ok —— {verified} 条 arXiv 引用的题目和作者一致；"
            f"{len(manual)} 条非 arXiv 引用有明确的人工核对来源"
        )
    else:
        print(f"ok —— {verified} 条引用的题目和作者都和 arXiv 一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
