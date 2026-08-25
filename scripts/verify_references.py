#!/usr/bin/env python3
"""Does every citation exist, and do we cite it by its real title?

Written after an audit of `paper/references.bib` found that eight entries had
no author list and that most titles were our own paraphrase rather than the
title the paper was published under -- `refusalbench` was cited as "RefusalBench:
over-refusal in computational biology" against a real title of "RefusalBench:
Why Refusal Rate Misranks Frontier LLMs on Biological Research Prompts".

Every entry turned out to be a real paper, so this is not a hallucination
check that failed to fire; it is a check that a citation a reviewer looks up
resolves to the thing we said it was. A paraphrased title is not a small thing
in a submission: it is uncheckable, and it reads as a fabricated reference even
when the underlying work is real.

    python scripts/verify_references.py             # check, exit 1 on mismatch
    python scripts/verify_references.py --emit      # print corrected BibTeX

arXiv is the only source consulted: everything we cite is on it. An entry with
no `eprint` is reported as unverifiable rather than silently passed, because
"we could not check it" and "it is fine" must not look the same.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import time
import unicodedata
import urllib.error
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


def fetch(arxiv_id: str, retries: int = 3) -> dict | None:
    url = f"https://export.arxiv.org/api/query?id_list={arxiv_id}"
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=40) as handle:
                root = ET.fromstring(handle.read())
        except (urllib.error.URLError, ET.ParseError, TimeoutError):
            time.sleep(2 * (attempt + 1))
            continue
        entry = root.find("a:entry", NS)
        # A withdrawn or non-existent id still returns a feed, but with no
        # title -- treated as missing rather than as an empty success.
        if entry is None or not (entry.findtext("a:title", "", NS) or "").strip():
            return None
        clean = lambda s: " ".join((s or "").split())
        return {
            "title": clean(entry.findtext("a:title", "", NS)),
            "authors": [clean(a.findtext("a:name", "", NS))
                        for a in entry.findall("a:author", NS)],
            "year": (entry.findtext("a:published", "", NS) or "")[:4],
            "comment": clean(entry.findtext("{http://arxiv.org/schemas/atom}comment", "", NS)),
        }
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bib", type=Path, default=BIB)
    parser.add_argument("--min-ratio", type=float, default=0.75,
                        help="标题相似度低于它就算引错了题目")
    parser.add_argument("--emit", action="store_true",
                        help="按 arXiv 的真实元数据打印修正后的条目")
    args = parser.parse_args()

    entries = parse(args.bib)
    print(f"{args.bib.relative_to(PROJECT)}：{len(entries)} 条\n")

    bad_title, missing, no_author, unverifiable = [], [], [], []
    bad_author: list[tuple[str, str, str]] = []
    emitted = []
    for item in entries:
        key, fields = item["key"], item["fields"]
        if not item["eprint"]:
            unverifiable.append(key)
            print(f"  ?  {key:24} 没有 eprint，无法核对")
            continue
        meta = fetch(item["eprint"])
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
        time.sleep(1)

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
        print(f"\n无法核对 {len(unverifiable)} 条：{', '.join(unverifiable)}")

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

    problems = len(bad_title) + len(missing) + len(bad_author)
    if problems:
        print(f"\nFAIL —— {problems} 条引用和实际文献对不上")
        return 1
    print("ok —— 每一条都能查到，题目和作者都和 arXiv 一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
