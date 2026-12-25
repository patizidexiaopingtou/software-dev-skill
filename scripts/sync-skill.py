#!/usr/bin/env python3
"""从 software-dev skill 唯一源目录生成跨工具版本（仅使用 Python 标准库）。

支持格式：
- skill-dir   : 完整可安装 skill 目录包（排除 _dev/.git/.github/__pycache__/*.py[cod]/.env*）
- single-file : 剥离 frontmatter 的单文件规则版（适用于 AGENTS.md / CLAUDE.md / copilot-instructions.md）
- cursor-mdc  : 带 Cursor .mdc YAML frontmatter 的单文件规则版
"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import sys
from dataclasses import dataclass


EXCLUDED_DIRS = frozenset(
    {
        "_dev",
        ".git",
        ".github",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)
EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".pyd")
EXCLUDED_NAMES = frozenset({".DS_Store", "Thumbs.db"})
DEFAULT_REFS_DIR = ".ai/software-dev/references"
REF_LINK_RE = re.compile(r"(?<![A-Za-z0-9_./-])references/([A-Za-z0-9_.-]+\.md)")


@dataclass(frozen=True)
class PlannedAction:
    kind: str  # "MKDIR" | "WRITE" | "COPY" | "REMOVE"
    detail: str


def normalize_lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_utf8_lf(path: pathlib.Path, text: str) -> None:
    normalized = normalize_lf(text)
    if normalized and not normalized.endswith("\n"):
        normalized += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(normalized.encode("utf-8"))


def read_utf8_no_bom(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"文件包含 UTF-8 BOM: {path}")
    return raw.decode("utf-8")


def parse_skill_markdown(text: str) -> tuple[dict[str, str], str]:
    """解析 SKILL.md 的 YAML frontmatter 与正文。"""
    normalized = normalize_lf(text)
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md 缺少起始 YAML frontmatter 分隔符 '---'")

    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError("SKILL.md 缺少结束 YAML frontmatter 分隔符 '---'")

    fm: dict[str, str] = {}
    current_key: str | None = None
    for idx, line in enumerate(lines[1:end_idx], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[0].isspace():
            if current_key is None:
                raise ValueError(f"SKILL.md frontmatter 第 {idx} 行缩进无效: {line!r}")
            prev = fm[current_key]
            fm[current_key] = f"{prev} {stripped}".strip() if prev else stripped
            continue
        match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not match:
            raise ValueError(f"SKILL.md frontmatter 第 {idx} 行格式错误: {line!r}")
        key, val = match.group(1), match.group(2).strip()
        if val in {"|", ">", "|-", ">-"}:
            val = ""
        fm[key] = val
        current_key = key

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return fm, body


def unquote_yaml_scalar(value: str) -> str:
    val = " ".join(value.split()).strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        return val[1:-1]
    return val


def format_yaml_scalar(value: str) -> str:
    clean = " ".join(value.split()).strip()
    needs_quotes = (
        not clean
        or ": " in clean
        or clean.endswith(":")
        or clean[0] in {"-", "?", "[", "{", "#", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`"}
    )
    if needs_quotes:
        escaped = clean.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return clean


def rewrite_reference_paths(body: str, refs_dir: str) -> str:
    prefix = refs_dir.replace("\\", "/").rstrip("/")
    if not prefix:
        prefix = "."
    return REF_LINK_RE.sub(lambda m: f"{prefix}/{m.group(1)}", body)


def is_excluded_rel_path(rel_path: pathlib.Path) -> bool:
    parts = rel_path.parts
    if not parts:
        return False
    for part in parts[:-1]:
        if part in EXCLUDED_DIRS:
            return True
    name = parts[-1]
    if name in EXCLUDED_DIRS or name in EXCLUDED_NAMES:
        return True
    if name.endswith(EXCLUDED_SUFFIXES):
        return True
    if name == ".env" or name.startswith(".env."):
        return True
    return False


def is_nonempty_target(path: pathlib.Path) -> bool:
    if not path.exists():
        return False
    if path.is_dir():
        return any(path.iterdir())
    return path.is_file() and path.stat().st_size > 0


def copy_file_normalized(src: pathlib.Path, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes()
    if b"\x00" not in raw:
        try:
            text = raw.decode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
            write_utf8_lf(dst, text)
            shutil.copymode(src, dst)
            return
        except UnicodeDecodeError:
            pass
    shutil.copy2(src, dst)


def collect_skill_dir_files(source: pathlib.Path) -> list[tuple[pathlib.Path, pathlib.Path]]:
    files: list[tuple[pathlib.Path, pathlib.Path]] = []
    for item in sorted(source.rglob("*")):
        rel = item.relative_to(source)
        if is_excluded_rel_path(rel):
            continue
        if item.is_file():
            files.append((item, rel))
    return files


def resolve_refs_target(output_file: pathlib.Path, refs_dir_arg: str) -> pathlib.Path:
    refs_path = pathlib.Path(refs_dir_arg)
    if refs_path.is_absolute():
        return refs_path.resolve()
    return (output_file.resolve().parent / refs_path).resolve()


def build_single_file_content(skill_name: str, rewritten_body: str) -> str:
    header = (
        f"<!-- Generated by scripts/sync-skill.py from `{skill_name}` skill. "
        "Do not edit directly; update the source skill instead. -->\n\n"
    )
    return header + rewritten_body.lstrip("\n")


def build_cursor_mdc_content(skill_name: str, description: str, rewritten_body: str) -> str:
    desc_yaml = format_yaml_scalar(description)
    frontmatter = f"---\ndescription: {desc_yaml}\nglobs:\nalwaysApply: false\n---\n\n"
    note = (
        f"<!-- Generated by scripts/sync-skill.py from `{skill_name}` skill. "
        "Do not edit directly; update the source skill instead. -->\n\n"
    )
    return frontmatter + note + rewritten_body.lstrip("\n")


def run_sync(
    source: pathlib.Path,
    fmt: str,
    output: pathlib.Path,
    refs_dir: str,
    copy_refs: bool,
    dry_run: bool,
    force: bool,
) -> list[PlannedAction]:
    source = source.resolve()
    output_resolved = output.resolve()

    if not source.is_dir():
        raise ValueError(f"源目录不存在: {source}")
    skill_md = source / "SKILL.md"
    if not skill_md.is_file():
        raise ValueError(f"源目录缺少 SKILL.md: {source}")

    skill_text = read_utf8_no_bom(skill_md)
    fm, body = parse_skill_markdown(skill_text)
    skill_name = unquote_yaml_scalar(fm.get("name", "software-dev")) or "software-dev"
    description = unquote_yaml_scalar(fm.get("description", ""))
    if fmt == "cursor-mdc" and not description:
        raise ValueError("SKILL.md frontmatter 缺少有效的 description，无法生成 cursor-mdc")

    actions: list[PlannedAction] = []

    if fmt == "skill-dir":
        if output_resolved == source or source in output_resolved.parents:
            raise ValueError(f"输出目录不能与源目录相同或位于其子目录外层冲突位置: {output_resolved}")
        if output.exists():
            if not force and (output.is_file() or is_nonempty_target(output)):
                raise FileExistsError(f"目标路径已存在且非空: {output}（请使用 --force 覆盖）")
            if force and (output.is_file() or is_nonempty_target(output)):
                actions.append(PlannedAction("REMOVE", str(output)))

        file_pairs = collect_skill_dir_files(source)
        actions.append(PlannedAction("MKDIR", str(output)))
        for src_file, rel in file_pairs:
            actions.append(PlannedAction("COPY", f"{src_file} -> {output / rel}"))

        if not dry_run:
            if force and output.exists():
                if output.is_dir():
                    shutil.rmtree(output)
                else:
                    output.unlink()
            output.mkdir(parents=True, exist_ok=True)
            for src_file, rel in file_pairs:
                copy_file_normalized(src_file, output / rel)
        return actions

    # single-file / cursor-mdc
    if output.exists():
        if output.is_dir():
            raise IsADirectoryError(f"格式 {fmt} 的 --output 应为文件路径，但目标已是目录: {output}")
        if not force and is_nonempty_target(output):
            raise FileExistsError(f"目标文件已存在且非空: {output}（请使用 --force 覆盖）")

    rewritten_body = rewrite_reference_paths(body, refs_dir)
    if fmt == "single-file":
        rendered = build_single_file_content(skill_name, rewritten_body)
    elif fmt == "cursor-mdc":
        rendered = build_cursor_mdc_content(skill_name, description, rewritten_body)
    else:
        raise ValueError(f"不支持的格式: {fmt}")

    ref_files: list[pathlib.Path] = []
    target_refs_dir: pathlib.Path | None = None
    if copy_refs:
        src_refs_dir = source / "references"
        if not src_refs_dir.is_dir():
            raise ValueError(f"启用了 --copy-refs 但源目录缺少 references/: {src_refs_dir}")
        ref_files = sorted(p for p in src_refs_dir.glob("*.md") if p.is_file())
        if not ref_files:
            raise ValueError(f"启用了 --copy-refs 但 references/ 下没有 .md 文件: {src_refs_dir}")
        target_refs_dir = resolve_refs_target(output, refs_dir)
        if target_refs_dir.exists():
            if target_refs_dir.is_file():
                raise FileExistsError(f"--refs-dir 目标路径已是文件而非目录: {target_refs_dir}")
            if not force and is_nonempty_target(target_refs_dir):
                raise FileExistsError(f"目标参考目录已存在且非空: {target_refs_dir}（请使用 --force 覆盖）")

    actions.append(PlannedAction("WRITE", str(output)))
    if copy_refs and target_refs_dir is not None:
        actions.append(PlannedAction("MKDIR", str(target_refs_dir)))
        for ref_file in ref_files:
            actions.append(PlannedAction("COPY", f"{ref_file} -> {target_refs_dir / ref_file.name}"))

    if not dry_run:
        write_utf8_lf(output, rendered)
        if copy_refs and target_refs_dir is not None:
            target_refs_dir.mkdir(parents=True, exist_ok=True)
            for ref_file in ref_files:
                copy_file_normalized(ref_file, target_refs_dir / ref_file.name)

    return actions


def build_parser() -> argparse.ArgumentParser:
    default_source = pathlib.Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="从 software-dev skill 唯一源目录同步生成跨工具版本")
    parser.add_argument(
        "--source",
        default=str(default_source),
        help="skill 源目录路径（默认：脚本所在目录的上级目录）",
    )
    parser.add_argument(
        "--format",
        required=True,
        choices=["skill-dir", "single-file", "cursor-mdc"],
        help="导出格式：skill-dir | single-file | cursor-mdc",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="输出路径（skill-dir 为目录路径，single-file/cursor-mdc 为文件路径）",
    )
    parser.add_argument(
        "--refs-dir",
        default=DEFAULT_REFS_DIR,
        help=f"单文件模式下 references/ 路径重写目标（默认：{DEFAULT_REFS_DIR}）",
    )
    parser.add_argument(
        "--copy-refs",
        action="store_true",
        help="在 single-file / cursor-mdc 模式下同步复制 references/*.md 到 --refs-dir",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅打印计划操作清单，不实际写入文件",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="允许覆盖已存在的非空输出目标",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    source = pathlib.Path(args.source)
    output = pathlib.Path(args.output)

    try:
        actions = run_sync(
            source=source,
            fmt=args.format,
            output=output,
            refs_dir=args.refs_dir,
            copy_refs=args.copy_refs,
            dry_run=args.dry_run,
            force=args.force,
        )
    except (ValueError, FileExistsError, IsADirectoryError, UnicodeDecodeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    prefix = "[DRY-RUN]" if args.dry_run else "[SYNC]"
    for act in actions:
        print(f"{prefix} {act.kind}: {act.detail}")
    print(f"\n[PASS] {'预演' if args.dry_run else '同步'}完成（格式: {args.format}，共 {len(actions)} 项操作）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
