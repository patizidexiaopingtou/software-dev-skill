#!/usr/bin/env python3
"""校验 software-dev skill 仓库结构与硬性约束（仅使用 Python 标准库）。"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys


ALLOWED_FRONTMATTER_KEYS = {"name", "description"}
SKILL_INTERNAL_PREFIXES = ("references/", "scripts/")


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


def parse_frontmatter(text: str, errors: list[str]) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        errors.append("[frontmatter] SKILL.md 缺少起始 '---'")
        return {}
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        errors.append("[frontmatter] SKILL.md 缺少结束 '---'")
        return {}

    fm_lines = lines[1:end_idx]
    data: dict[str, str] = {}
    current_key: str | None = None
    for idx, line in enumerate(fm_lines, start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            if current_key is None:
                errors.append(f"[frontmatter] 第 {idx} 行缩进无效: {line!r}")
            else:
                data[current_key] = (data[current_key] + "\n" + line.strip()).strip()
            continue
        match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not match:
            errors.append(f"[frontmatter] 第 {idx} 行无法解析为 key: value: {line!r}")
            continue
        key, value = match.group(1), match.group(2).strip()
        if key in data:
            errors.append(f"[frontmatter] 重复字段: {key}")
        data[key] = value
        current_key = key

    keys = set(data.keys())
    extra = sorted(keys - ALLOWED_FRONTMATTER_KEYS)
    missing = sorted(ALLOWED_FRONTMATTER_KEYS - keys)
    if extra:
        errors.append(f"[frontmatter] 存在不允许的字段: {', '.join(extra)}（仅允许 name、description）")
    if missing:
        errors.append(f"[frontmatter] 缺少必需字段: {', '.join(missing)}")
    for key in sorted(ALLOWED_FRONTMATTER_KEYS & keys):
        val = data[key].strip().strip("\"'")
        if not val or val in {"|", ">", "|-", ">-"}:
            errors.append(f"[frontmatter] 字段 '{key}' 值为空")
    return data


def is_template_path(ref: str) -> bool:
    return any(ch in ref for ch in ("<", ">", "*", "{", "}"))


def extract_skill_refs(text: str) -> set[str]:
    refs: set[str] = set()

    # 1. 行内代码反引号：`references/foo.md` 或 `scripts/bar.py`
    for match in re.finditer(r"`([^`\r\n]+)`", text):
        candidate = match.group(1).strip().replace("\\", "/")
        # 取首个 token，避免把带参数的命令误当路径
        token = candidate.split()[0] if candidate else ""
        if token.startswith(SKILL_INTERNAL_PREFIXES):
            token = token.split("#", 1)[0].rstrip(".,;:")
            if not is_template_path(token) and not token.endswith("/"):
                refs.add(token)

    # 2. Markdown 链接：[label](path)
    for match in re.finditer(r"\[[^\]]*\]\(([^)\r\n]+)\)", text):
        target = match.group(1).strip().split()[0].replace("\\", "/")
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = target.split("#", 1)[0]
        if target.startswith(SKILL_INTERNAL_PREFIXES) and not is_template_path(target) and not target.endswith("/"):
            refs.add(target)

    # 3. 围栏代码块里的目录树（如 README.md 的结构树）
    in_fence = False
    current_dir: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            current_dir = None
            continue
        if not in_fence:
            continue
        # 去掉行内注释 `# ...`
        code_part = line.split("#", 1)[0].rstrip()
        if not code_part.strip():
            continue
        indent = len(code_part) - len(code_part.lstrip(" "))
        token = code_part.strip().replace("\\", "/")
        if indent == 0:
            if token in SKILL_INTERNAL_PREFIXES:
                current_dir = token
            else:
                current_dir = None
                if token.startswith(SKILL_INTERNAL_PREFIXES) and not is_template_path(token) and not token.endswith("/"):
                    refs.add(token)
        elif current_dir is not None:
            if not token.endswith("/") and not is_template_path(token) and " " not in token:
                refs.add(f"{current_dir}{token}")

    return refs


def check_skill(
    root: pathlib.Path,
    max_lines: int,
    max_chars: int,
    warn_line_chars: int,
) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    infos: list[str] = []

    skill_path = root / "SKILL.md"
    if not skill_path.is_file():
        errors.append("[缺失] 未找到 SKILL.md")
        return errors, warnings, infos

    skill_text = read_utf8_no_bom(skill_path, errors, "SKILL.md")
    if skill_text is None:
        return errors, warnings, infos

    # 1. 双门禁检查：字符数硬上限 + 行数上限 + 单行过密提醒
    lines = skill_text.splitlines()
    line_count = len(lines)
    char_count = len(skill_text)
    byte_count = len(skill_text.encode("utf-8"))
    if char_count > max_chars:
        errors.append(f"[字符超限] SKILL.md 共 {char_count} 字符，超过上限 {max_chars} 字符")
    if line_count > max_lines:
        errors.append(f"[行数超限] SKILL.md 共 {line_count} 行，超过上限 {max_lines} 行")
    infos.append(f"SKILL.md 体积: {line_count}/{max_lines} 行, {char_count}/{max_chars} 字符 ({byte_count} B)")

    # 跳过 frontmatter 检查正文过密行
    fm_end = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                fm_end = i + 1
                break
    for lineno, ln in enumerate(lines[fm_end:], start=fm_end + 1):
        if len(ln) > warn_line_chars:
            warnings.append(f"[单行过密] SKILL.md 第 {lineno} 行共 {len(ln)} 字符（建议 <= {warn_line_chars}，可拆行或下沉 references）")

    # 2. frontmatter 检查
    parse_frontmatter(skill_text, errors)

    # 3. SKILL.md 引用检查
    skill_refs = extract_skill_refs(skill_text)
    for ref in sorted(skill_refs):
        if not (root / ref).is_file():
            errors.append(f"[断链] SKILL.md 引用的文件不存在: {ref}")
    infos.append(f"SKILL.md 内部引用数: {len(skill_refs)}")

    # 4. README.md 引用与编码检查
    readme_path = root / "README.md"
    if readme_path.is_file():
        readme_text = read_utf8_no_bom(readme_path, errors, "README.md")
        if readme_text is not None:
            readme_refs = extract_skill_refs(readme_text)
            for ref in sorted(readme_refs):
                if not (root / ref).is_file():
                    errors.append(f"[断链] README.md 引用的文件不存在: {ref}")
            infos.append(f"README.md 内部引用数: {len(readme_refs)}")

    # 5. references/*.md 标题、编码与索引覆盖检查
    refs_dir = root / "references"
    if not refs_dir.is_dir():
        errors.append("[缺失] 未找到 references/ 目录")
    else:
        ref_files = sorted(refs_dir.glob("*.md"))
        if not ref_files:
            errors.append("[缺失] references/ 目录下没有任何 .md 文件")
        for ref_file in ref_files:
            rel = f"references/{ref_file.name}"
            content = read_utf8_no_bom(ref_file, errors, rel)
            if content is None:
                continue
            has_h1 = any(re.match(r"^#\s+\S", ln) for ln in content.splitlines())
            if not has_h1:
                errors.append(f"[缺少标题] {rel}: 未找到一级标题（'# 标题'）")
            if rel not in skill_refs:
                errors.append(f"[未索引] {rel}: 未在 SKILL.md 中引用")
        infos.append(f"references/*.md 文件数: {len(ref_files)}")

    return errors, warnings, infos


def main(argv: list[str] | None = None) -> int:
    default_root = pathlib.Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="校验 software-dev skill 结构与规范")
    parser.add_argument(
        "root",
        nargs="?",
        default=str(default_root),
        help="skill 根目录路径（默认：脚本所在目录的上级目录）",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=110,
        help="SKILL.md 最大允许行数（默认：110）",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=5500,
        help="SKILL.md 最大允许字符数（默认：5500）",
    )
    parser.add_argument(
        "--warn-line-chars",
        type=int,
        default=150,
        help="SKILL.md 正文单行长度告警阈值（默认：150）",
    )
    args = parser.parse_args(argv)

    root = pathlib.Path(args.root).resolve()
    errors, warnings, infos = check_skill(root, args.max_lines, args.max_chars, args.warn_line_chars)

    for info in infos:
        print(f"[INFO] {info}")
    for warn in warnings:
        print(f"[WARN] {warn}")
    if errors:
        print(f"\n校验失败（共 {len(errors)} 项错误）：")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("\n[PASS] 所有校验均通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
