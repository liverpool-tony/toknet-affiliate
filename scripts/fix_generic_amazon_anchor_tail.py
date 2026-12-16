#!/usr/bin/env python3
"""amazon-generic-anchor-tail-1216 — rewrite remaining generic Amazon anchors.

Scope: active indexable articles only (skip redirect / noindex / draft).
Rule: rewrite the anchor LABEL to name the product the link actually searches
(read from the s?k= query of the URL itself), keep the URL byte-identical.
No /dp/ conversion (ASIN unverifiable). No URL changes.

Anchor labels that name a brand token / category word are skipped (no pushing).

Usage: fix_generic_amazon_anchor_tail.py [--apply]
"""
import os
import re
import sys
import glob
from urllib.parse import unquote_plus

ARTICLES_DIR = os.path.expanduser(
    "~/Projects/toknet-affiliate/astro/src/content/articles"
)

# (filename, product name as searched by the link target)
# Product names are read from the link's own s?k= query — no fabrication.
TARGETS = {
    "ai-voice-recorder-buying-guide-2026.md": [
        ("PLAUD NOTE Pro 2026", "PLAUD NOTE Pro"),
        ("Notta AI 2026", "Notta"),
        ("Plaud NotePin S 2026", "Plaud NotePin S"),
        ("Notta Memo", "Notta Memo"),
        ("InnAIO T10", "InnAIO T10"),
    ],
    "20260622-ニュース2026年06月22日snsで話題のeven-realities-g2徹底レビューai共創レ.md": [
        ("Even Realities G2", "Even Realities G2"),
    ],
    "20260630-ニュース2026年06月30日snsで話題のスマートペンダント徹底レビューai共創レビュー研究所.md": [
        ("Limitless Pendant", "Limitless Pendant"),
        ("Rabbit R2", "Rabbit R2"),
    ],
    "20260725-ニュース2026年07月25日snsで話題のmetaグラス徹底レビュー.md": [
        ("Ray-Ban Meta", "Ray-Ban Meta"),
    ],
    "20260726-ニュース2026年07月26日snsで話題のaiガジェット徹底レビュー.md": [
        ("PLAUD NOTE", "PLAUD NOTE"),
        ("Ray-Ban Meta", "Ray-Ban Meta"),
    ],
    "20260802-ニュース2026年08月02日snsで話題のaiガジェット徹底レビュー.md": [
        ("Plaud NotePin S", "Plaud NotePin S"),
        ("Notta Memo", "Notta Memo"),
        ("InnAIO T10", "InnAIO T10"),
    ],
    "20260805-ニュース2026年08月05日snsで話題のリアルタイム翻訳徹底レビュー.md": [
        ("ポケトーク S2", "ポケトーク S2"),
        ("Vasco V4", "Vasco V4"),
        ("Timekettle W4", "Timekettle W4"),
    ],
}

ANCHOR_RE = re.compile(r"\[Amazonで([^\]]*)\]\((https?://www\.amazon\.co\.jp/s\?k=([^&)]+)[^)]*)\)")


def is_active_indexable(fm: str) -> bool:
    return not (
        re.search(r"^articleType:\s*[\"']?redirect", fm, re.M)
        or re.search(r"^noindex:\s*true", fm, re.M)
        or re.search(r"^draft:\s*true", fm, re.M)
    )


def required_keys_ok(fm: str) -> list:
    missing = [k for k in ("title", "description", "category", "tags")
               if not re.search(rf"^{k}:", fm, re.M)]
    return missing


def process(apply: bool):
    total = 0
    changed_files = []
    for fname, pairs in TARGETS.items():
        path = os.path.join(ARTICLES_DIR, fname)
        if not os.path.exists(path):
            print(f"!! MISSING {fname}")
            continue
        content = open(path, encoding="utf-8").read()
        parts = content.split("---", 2)
        if len(parts) < 3:
            print(f"!! BAD FRONTMATTER {fname}")
            continue
        fm, body = parts[1], parts[2]
        if not is_active_indexable(fm):
            print(f"-- SKIP not active-indexable: {fname}")
            continue

        qmap = {q: prod for q, prod in pairs}
        new_body, _n = ANCHOR_RE.subn(_repl(qmap), body)
        n = sum(1 for a, b in zip(body.split("\n"), new_body.split("\n")) if a != b)
        # report per-anchor
        for m in ANCHOR_RE.finditer(body):
            q = unquote_plus(m.group(3))
            prod = qmap.get(q)
            flag = "FIX " if prod else "pass"
            print(f"   {flag} {fname[:36]} label=[Amazonで{m.group(1)}] q={q!r}"
                  + (f" -> [Amazonで{prod}の価格を確認]" if prod else ""))
        if n:
            total += n
            changed_files.append(fname)
            if apply:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("---" + fm + "---" + new_body)
                # post-write validation
                chk = open(path, encoding="utf-8").read()
                p2 = chk.split("---", 2)
                miss = required_keys_ok(p2[1])
                print(f"   WRITE {fname}: keys_missing={miss or 'none'}")
    print(f"\nTOTAL_REWRITTEN={total} FILES={len(changed_files)}")
    for f in changed_files:
        print("  -", f)


def _repl(qmap):
    def inner(m):
        label, url, qenc = m.group(1), m.group(2), m.group(3)
        q = unquote_plus(qenc)
        prod = qmap.get(q)
        if not prod:
            return m.group(0)
        return f"[Amazonで{prod}の価格を確認]({url})"
    return inner


def main():
    apply = "--apply" in sys.argv
    print(f"MODE={'APPLY' if apply else 'DRY'}")
    process(apply)


if __name__ == "__main__":
    main()
