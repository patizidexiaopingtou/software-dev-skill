#!/usr/bin/env python3
"""校验目标项目 docs/ai 与知识库（kb）规范（仅使用 Python 标准库）。

检查项（硬校验，失败返回退出码 1）：
1. docs/ai/STATE.md（如存在）：UTF-8 无 BOM，行数 <= 60。
2. docs/ai/kb/（如存在）：
   - 存在 kb/INDEX.md；
   - 所有 INDEX.md 中引用的路径均存在；
   - kb/ 下所有 L2 文档均已被对应 INDEX.md（或总 INDEX.md）收录，子目录 INDEX.md 已被总 INDEX.md 收录；
   - 每个 L2 文档：UTF-8 无 BOM、行数 <= 150、头部 frontmatter 字段齐全（summary/when/tags/verified 且非空）、含一级标题。

附加提醒（仅 WARN，不影响退出码）：
- AGENTS.md > 40 行；docs/ai/PROJECT.md > 80 行。
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys


REQUIRED_L2_FIELDS = ("summary", "when", "tags", "verified")
MD_PATH_RE = re.compile(r"(?<![A-Za-z0-9_:/.-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.md)(?![A-Za-z0-9_.-])")


def read_utf8_no_bom(path: pathlib.Path, errors: list[str], rel: str) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        errors.append(f"[读取失败] {rel}: {exc}")
        return None
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"[编码错误] {rel}: 含有 UTF-8 BOM")
        raw = raw[3:]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"[编码错误] {rel}: 非合法 UTF-8 ({exc})")
        return None


def parse_l2_frontmatter(text: str, errors: list[str], rel: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        errors.append(f"[L2头部缺失] {rel}: 缺少 YAML frontmatter 起始 '---'")
        return {}
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        errors.append(f"[L2头部错误] {rel}: 缺少 YAML frontmatter 结束 '---'")
        return {}

    data: dict[str, str] = {}
    current_key: str | None = None
    for idx, line in enumerate(lines[1:end_idx], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[0].isspace() or stripped.startswith("- "):
            if current_key is not None:
                data[current_key] = (data[current_key] + "\n" + stripped).strip()
            else:
                errors.append(f"[L2头部错误] {rel}:{idx}: 无法归属的行 {line!r}")
            continue
        match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not match:
            errors.append(f"[L2头部错误] {rel}:{idx}: 无法解析为 key: value ({line!r})")
            continue
        key, val = match.group(1), match.group(2).strip()
        # 去掉行尾注释（仅处理常见 `# ...`）
        if "#" in val and not (val.startswith(("'", '"')) and val.endswith(("'", '"'))):
            val = re.sub(r"\s+#.*$", "", val).strip()
        data[key] = val
        current_key = key

    missing = [k for k in REQUIRED_L2_FIELDS if k not in data]
    if missing:
        errors.append(f"[L2头部字段缺失] {rel}: 缺少 {', '.join(missing)}")

    for k in REQUIRED_L2_FIELDS:
        if k not in data:
            continue
        val = data[k].strip()
        if k == "tags":
            if val.startswith("[") and val.endswith("]"):
                inner = [item.strip().strip("\"'") for item in val[1:-1].split(",") if item.strip().strip("\"'")]
                if not inner:
                    errors.append(f"[L2头部字段为空] {rel}: tags 列表为空")
            else:
                items = [ln.lstrip("- ").strip() for ln in val.splitlines() if ln.strip().lstrip("- ").strip()]
                if not items:
                    errors.append(f"[L2头部字段为空] {rel}: tags 为空")
        else:
            if not val.strip("\"'"):
                errors.append(f"[L2头部字段为空] {rel}: {k} 值为空")
    return data


def extract_index_paths(text: str) -> list[str]:
    """从 INDEX.md 提取引用的 .md 相对路径（仅解析显式链接与条目路径段，跳过说明文字中的文件名）。"""
    paths: list[str] = []
    seen: set[str] = set()
    in_fence = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        cleaned = re.sub(r"https?://\S+", "", stripped)
        candidates: list[str] = []

        # 1. 显式 Markdown 链接：[label](path.md)
        for m in re.finditer(r"\[[^\]]*\]\(([^)\r\n]+)\)", cleaned):
            target = m.group(1).strip().split()[0].split("#", 1)[0].replace("\\", "/")
            if target.endswith(".md") and not target.startswith(("http://", "https://")):
                candidates.append(target)

        # 2. 列表条目（- path.md — 摘要 — 何时读）：只扫第一个 `—`/`--`/` - ` 之前的路径段
        list_match = re.match(r"^(?:[-*+]|\d+\.)\s+(.*)$", cleaned)
        if list_match:
            head = re.split(r"\s*(?:—|--|\s-\s)\s*", list_match.group(1), maxsplit=1)[0]
            for m in MD_PATH_RE.finditer(head):
                candidates.append(m.group(1).replace("\\", "/"))
        # 3. 表格条目：仅扫首列单元格（跳过分隔行）
        elif cleaned.startswith("|") and not re.match(r"^\|\s*[-:]+", cleaned):
            cells = [c.strip() for c in cleaned.strip("|").split("|")]
            if cells:
                for m in MD_PATH_RE.finditer(cells[0]):
                    candidates.append(m.group(1).replace("\\", "/"))

        for cand in candidates:
            cand = cand.lstrip("./")
            if any(ch in cand for ch in ("<", ">", "*")):
                continue
            if cand not in seen:
                seen.add(cand)
                paths.append(cand)
    return paths


def resolve_index_target(
    raw_ref: str,
    index_file: pathlib.Path,
    kb_dir: pathlib.Path,
    docs_dir: pathlib.Path,
    project_root: pathlib.Path,
) -> pathlib.Path:
    """将 INDEX.md 中的路径解析为目标文件路径。"""
    if raw_ref.startswith("docs/ai/"):
        return (project_root / raw_ref).resolve()
    if raw_ref.startswith("kb/"):
        return (docs_dir / raw_ref).resolve()
    for candidate in (
        (index_file.parent / raw_ref).resolve(),
        (kb_dir / raw_ref).resolve(),
        (project_root / raw_ref).resolve(),
    ):
        if candidate.exists():
            return candidate
    return (index_file.parent / raw_ref).resolve()


def check_project(
    project_root: pathlib.Path,
    docs_rel: str,
    state_max: int,
    kb_max: int,
) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    infos: list[str] = []

    docs_dir = (project_root / docs_rel).resolve()
    if not docs_dir.is_dir():
        errors.append(f"[缺失] 未找到目录: {docs_rel}")
        return errors, warnings, infos

    # 软性检查：AGENTS.md 与 PROJECT.md 行数
    agents_path = project_root / "AGENTS.md"
    if agents_path.is_file():
        agents_text = read_utf8_no_bom(agents_path, errors, "AGENTS.md")
        if agents_text is not None:
            n = len(agents_text.splitlines())
            infos.append(f"AGENTS.md 行数: {n}")
            if n > 40:
                warnings.append(f"[行数偏长] AGENTS.md 共 {n} 行（建议 <= 40 行）")

    project_doc = docs_dir / "PROJECT.md"
    if project_doc.is_file():
        proj_text = read_utf8_no_bom(project_doc, errors, f"{docs_rel}/PROJECT.md")
        if proj_text is not None:
            n = len(proj_text.splitlines())
            infos.append(f"PROJECT.md 行数: {n}")
            if n > 80:
                warnings.append(f"[行数偏长] {docs_rel}/PROJECT.md 共 {n} 行（建议 <= 80 行）")

    # 1. STATE.md 硬检查
    state_path = docs_dir / "STATE.md"
    if state_path.is_file():
        state_text = read_utf8_no_bom(state_path, errors, f"{docs_rel}/STATE.md")
        if state_text is not None:
            state_lines = len(state_text.splitlines())
            infos.append(f"STATE.md 行数: {state_lines}/{state_max}")
            if state_lines > state_max:
                errors.append(f"[行数超限] {docs_rel}/STATE.md 共 {state_lines} 行，超过上限 {state_max} 行")
    else:
        infos.append(f"未发现 {docs_rel}/STATE.md（跳过 STATE 检查）")

    # 2. kb/ 检查（小项目无 kb 目录时跳过）
    kb_dir = docs_dir / "kb"
    if not kb_dir.is_dir():
        infos.append(f"未发现 {docs_rel}/kb/（小项目可无 kb，跳过 kb 检查）")
        return errors, warnings, infos

    root_index = kb_dir / "INDEX.md"
    if not root_index.is_file():
        errors.append(f"[缺失] 存在 {docs_rel}/kb/ 目录但缺少总索引 {docs_rel}/kb/INDEX.md")

    all_md_files = sorted(p.resolve() for p in kb_dir.rglob("*.md") if p.is_file())
    index_files = [p for p in all_md_files if p.name == "INDEX.md"]
    l2_files = [p for p in all_md_files if p.name != "INDEX.md"]

    indexed_targets: set[pathlib.Path] = set()
    root_indexed_targets: set[pathlib.Path] = set()

    for idx_file in index_files:
        rel_idx = idx_file.relative_to(project_root).as_posix()
        text = read_utf8_no_bom(idx_file, errors, rel_idx)
        if text is None:
            continue
        refs = extract_index_paths(text)
        for raw_ref in refs:
            target = resolve_index_target(raw_ref, idx_file, kb_dir, docs_dir, project_root)
            if not target.is_file():
                errors.append(f"[索引断链] {rel_idx} 引用了不存在的文件: {raw_ref}")
            else:
                indexed_targets.add(target)
                if idx_file == root_index.resolve():
                    root_indexed_targets.add(target)

    # 子目录 INDEX.md 应在总 INDEX.md 中被引用
    if root_index.is_file():
        for idx_file in index_files:
            if idx_file == root_index.resolve():
                continue
            if idx_file not in root_indexed_targets:
                rel_idx = idx_file.relative_to(project_root).as_posix()
                errors.append(f"[未收录] 子目录索引 {rel_idx} 未在 {docs_rel}/kb/INDEX.md 中引用")

    # 每个 L2 文件：必须在某 INDEX.md 中被收录 + 行数 <= kb_max + 头部字段齐全 + 一级标题
    for l2 in l2_files:
        rel_l2 = l2.relative_to(project_root).as_posix()
        if l2 not in indexed_targets:
            errors.append(f"[未收录] kb 文档 {rel_l2} 未出现在任何 INDEX.md 中")
        content = read_utf8_no_bom(l2, errors, rel_l2)
        if content is None:
            continue
        n_lines = len(content.splitlines())
        if n_lines > kb_max:
            errors.append(f"[行数超限] {rel_l2} 共 {n_lines} 行，超过上限 {kb_max} 行")
        parse_l2_frontmatter(content, errors, rel_l2)
        if not any(re.match(r"^#\s+\S", ln) for ln in content.splitlines()):
            errors.append(f"[缺少标题] {rel_l2}: 未找到一级标题（'# 标题'）")

    infos.append(f"kb INDEX 文件数: {len(index_files)}, L2 文档数: {len(l2_files)}")
    return errors, warnings, infos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验目标项目的 docs/ai 与 kb 知识库规范")
    parser.add_argument("project_root", nargs="?", default=".", help="目标项目根目录（默认当前目录）")
    parser.add_argument("--docs-dir", default="docs/ai", help="AI 交接文档目录（默认 docs/ai）")
    parser.add_argument("--state-max", type=int, default=60, help="STATE.md 最大行数（默认 60）")
    parser.add_argument("--kb-max", type=int, default=150, help="单个 kb L2 文档最大行数（默认 150）")
    args = parser.parse_args(argv)

    project_root = pathlib.Path(args.project_root).resolve()
    errors, warnings, infos = check_project(project_root, args.docs_dir, args.state_max, args.kb_max)

    for info in infos:
        print(f"[INFO] {info}")
    for warn in warnings:
        print(f"[WARN] {warn}")
    if errors:
        print(f"\n校验失败（共 {len(errors)} 项错误）：")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("\n[PASS] 项目文档校验全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
