#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Lint an agent skill bundle.

Usage:
    uv run "<skill-dir>/scripts/skill_lint.py" [bundle] [--json]

Exit code 1 when a Critical, or a Major that is not a duplicate candidate, is
present; 0 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FM = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*\r?\n?", re.S)
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SEE = re.compile(r"SEE\s+([A-Za-z0-9_./-]+\.md)#([A-Za-z0-9_.-]+)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.M)
FENCE = re.compile(r"```.*?```", re.S)
URL = re.compile(r"https?://\S+|mailto:\S+")
ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
WORD = re.compile(r"[a-z0-9]+")
INLINE = re.compile(r"`[^`\n]*`")
FLAG = re.compile(r"`--[a-z0-9-]+`", re.I)
DIRECT_ANSWER = re.compile(r"\bdefault:\s|\bexit (code|status)\b", re.I)
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_KEYS = {
    "name", "description", "license", "compatibility", "metadata",
    "allowed-tools", "disable-model-invocation",
}

DESC_SOFT = 300
DESC_HARD = 400
BODY_SOFT = 300
BODY_HARD = 500


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def slug(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"[\s_]+", "-", text).strip("-")


def headings(text: str) -> set[str]:
    return {slug(h) for h in HEADING.findall(FENCE.sub("", text))}


def frontmatter(text: str) -> tuple[dict[str, str] | None, str]:
    match = FM.match(text)
    if not match:
        return None, text
    fields: dict[str, str] = {}
    last: str | None = None
    block: list[str] | None = None
    block_mode = " "

    def close_block() -> None:
        nonlocal block, last
        if block is not None and last is not None:
            fields[last] = block_mode.join(part for part in block if part).strip()
        block = None

    for raw in match.group(1).splitlines():
        line = raw.rstrip()
        if block is not None:
            if not line.strip() or raw[:1] in (" ", "\t"):
                block.append(line.strip())
                continue
            close_block()
        match_key = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if match_key:
            key, value = match_key.group(1), match_key.group(2).strip()
            last = key
            if value in (">", "|", ">-", "|-", ">+", "|+"):
                block_mode = " " if value.startswith(">") else "\n"
                block = []
                fields[key] = ""
            else:
                fields[key] = value.strip("\"'")
        elif last and line.strip():
            fields[last] += " " + line.strip()
    close_block()
    return fields, text[match.end():]


def shingles(text: str, size: int) -> set[str]:
    text = FENCE.sub(" ", text)
    text = URL.sub(" ", text).lower()
    words = WORD.findall(text)
    return {" ".join(words[i:i + size]) for i in range(len(words) - size + 1)}


FUNCTION_WORDS = {
    "the", "a", "an", "of", "to", "and", "or", "for", "with", "on", "in", "from",
    "is", "are", "be", "not", "no", "by", "as", "at", "it", "that", "this",
}


def name_like(tokens: list[str]) -> bool:
    """A repeated proper name or identifier carries no rule; a repeated sentence does."""
    return not (set(tokens) & FUNCTION_WORDS)


def tokenize(text: str) -> list[tuple[str, int]]:
    """Words with their line numbers, skipping fenced code and URLs."""
    tokens: list[tuple[str, int]] = []
    in_fence = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or stripped.startswith("#"):
            continue
        tokens.extend((word, line_no) for word in WORD.findall(URL.sub(" ", line).lower()))
    return tokens


def shared_blocks(
    left: list[tuple[str, int]],
    right: list[tuple[str, int]],
    size: int = 8,
) -> list[tuple[int, int, int, list[str]]]:
    """Maximal runs of `size`-word shingles common to both token lists.

    Returns (left_line, right_line, length, tokens), longest first.
    """
    if len(left) < size or len(right) < size:
        return []
    first: dict[tuple[str, ...], int] = {}
    for i in range(len(right) - size + 1):
        first.setdefault(tuple(word for word, _ in right[i:i + size]), i)
    lw = [word for word, _ in left]
    covered = [tuple(lw[i:i + size]) in first for i in range(len(lw) - size + 1)]
    blocks: list[tuple[int, int, int, list[str]]] = []
    i = 0
    while i < len(covered):
        if not covered[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(covered) and covered[j + 1]:
            j += 1
        length = j - i + size
        right_start = first[tuple(lw[i:i + size])]
        blocks.append((left[i][1], right[right_start][1], length, lw[i:j + size]))
        i = j + 1
    return sorted(blocks, key=lambda block: block[2], reverse=True)


def link_targets(text: str) -> list[str]:
    clean = INLINE.sub(" ", FENCE.sub(" ", text))
    found = list(MD_LINK.findall(clean))
    found += [f"{m.group(1)}#{m.group(2)}" for m in SEE.finditer(clean)]
    return found


def code_derivable(line: str) -> bool:
    if DIRECT_ANSWER.search(line):
        return True
    return bool(FLAG.search(line)) and line.lstrip().startswith("| `--")


def resolve(base_file: Path, bundle: Path, target: str) -> tuple[Path | None, str]:
    path, _, anchor = target.partition("#")
    candidates = [base_file.parent / path, bundle / path] if path else [base_file]
    for candidate in candidates:
        if candidate.exists():
            return candidate, anchor
    return None, anchor


def lint(bundle: Path) -> list[dict]:
    findings: list[dict] = []

    def add(severity: str, file: Path, line: int, code: str, message: str, candidate: bool = False) -> None:
        findings.append(
            {
                "severity": severity,
                "file": rel(file, bundle),
                "line": line,
                "code": code,
                "message": message,
                "candidate": candidate,
            }
        )

    skill = bundle / "SKILL.md"
    if not skill.is_file():
        add("critical", skill, 0, "no-skill-md", "SKILL.md is missing")
        return findings

    text = read(skill)
    fields, body = frontmatter(text)
    if fields is None:
        add("critical", skill, 1, "no-frontmatter", "frontmatter block is missing or not at line 1")
        fields = {}

    for key in fields:
        if key not in ALLOWED_KEYS:
            add("major", skill, 1, "unknown-key", f"frontmatter key `{key}` is not allowed")

    name = fields.get("name", "")
    if not name:
        add("critical", skill, 1, "no-name", "frontmatter has no `name`")
    else:
        if not NAME.fullmatch(name) or len(name) > 64:
            add("critical", skill, 1, "name-format", f"name `{name}` must be 1-64 chars of a-z0-9 with single hyphens")
        if name != bundle.name:
            add("critical", skill, 1, "name-mismatch", f"name `{name}` does not match directory `{bundle.name}`")

    description = fields.get("description", "")
    if not description:
        add("critical", skill, 1, "no-description", "frontmatter has no `description`")
    else:
        length = len(description)
        if length > 1024:
            add("critical", skill, 1, "description-long", f"description is {length} chars, ceiling is 1024")
        elif length > DESC_HARD:
            add("major", skill, 1, "description-bloated", f"description is {length} chars, target is {DESC_SOFT}")
        elif length > DESC_SOFT:
            add("minor", skill, 1, "description-sized", f"description is {length} chars, target is {DESC_SOFT}")
    for key, value in fields.items():
        for char in "<>":
            if char in value:
                add("critical", skill, 1, "frontmatter-yaml", f"`{char}` inside frontmatter value `{key}` breaks YAML consumers")

    body_lines = len(body.splitlines())
    if body_lines > BODY_HARD:
        add("critical", skill, 1, "body-over-budget", f"body is {body_lines} lines, limit is {BODY_HARD}")
    elif body_lines >= BODY_SOFT:
        add("minor", skill, 1, "body-at-budget", f"body is {body_lines} lines, split from {BODY_SOFT}")

    for line_no, line in enumerate(body.splitlines(), start=1):
        if code_derivable(line):
            add("minor", skill, line_no, "code-derivable", "line may restate what --help or the code already answers")

    markdown = sorted(bundle.rglob("*.md"))
    for file in markdown:
        content = read(file)
        if ZERO_WIDTH.search(content):
            line = next((i for i, l in enumerate(content.splitlines(), 1) if ZERO_WIDTH.search(l)), 1)
            add("critical", file, line, "hidden-unicode", "zero-width or bidi character found")

        seen: set[str] = set()
        for target in link_targets(content):
            if any(ch in target for ch in "<>{}") or target.startswith(("http://", "https://", "mailto:")):
                continue
            if target in seen:
                continue
            seen.add(target)
            resolved, anchor = resolve(file, bundle, target)
            line = next((i for i, l in enumerate(content.splitlines(), 1) if target in l), 1)
            if resolved is None:
                add("critical", file, line, "broken-link", f"pointer `{target}` does not resolve")
                continue
            if anchor and slug(anchor) not in headings(read(resolved)):
                add("critical", file, line, "broken-anchor", f"anchor `#{anchor}` not found in `{rel(resolved, bundle)}`")

    if description:
        body_shingles = shingles(body, 4)
        description_shingles = shingles(description, 4)
        if len(description_shingles) >= 3:
            hits = len(description_shingles & body_shingles)
            ratio = hits / len(description_shingles)
            if ratio >= 0.4:
                add("major", skill, 1, "description-in-body", f"{hits}/{len(description_shingles)} description phrases repeat in the body")

    tokens = {p: tokenize(read(p)) for p in markdown}
    sources = [p for p in markdown if len(tokens[p]) >= 40]
    for index, left in enumerate(sources):
        for right in sources[index + 1:]:
            blocks = [
                block for block in shared_blocks(tokens[left], tokens[right])
                if not name_like(block[3])
            ]
            if not blocks:
                continue
            seen: set[str] = set()
            kept = 0
            for _left_line, right_line, length, words in blocks:
                span = " ".join(words)
                if span in seen:
                    continue
                seen.add(span)
                kept += 1
                if kept > 3:
                    break
                severity = "major" if length >= 12 else "minor"
                add(
                    severity,
                    right,
                    right_line,
                    "duplicate-candidate",
                    f"{length} shared words with `{rel(left, bundle)}`: \"{span[:90]}\"",
                    candidate=True,
                )

    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint an agent skill bundle.")
    parser.add_argument("bundle", nargs="?", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--json", action="store_true", help="print machine-readable findings")
    args = parser.parse_args(argv)

    bundle = Path(args.bundle).resolve()
    findings = lint(bundle)
    summary = {level: sum(1 for f in findings if f["severity"] == level) for level in ("critical", "major", "minor")}
    candidates = sum(1 for f in findings if f.get("candidate"))
    blocking = [
        f for f in findings
        if f["severity"] == "critical" or (f["severity"] == "major" and not f.get("candidate"))
    ]

    if args.json:
        print(json.dumps(
            {"bundle": str(bundle), "summary": summary, "candidates": candidates, "findings": findings},
            indent=2,
        ))
    else:
        for finding in findings:
            print(f"{finding['severity'].upper():8} {finding['file']}:{finding['line']}  {finding['code']}  {finding['message']}")
        print(f"\n{summary['critical']} critical, {summary['major']} major, {summary['minor']} minor"
              f" ({candidates} duplicate candidates need triage)")

    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
