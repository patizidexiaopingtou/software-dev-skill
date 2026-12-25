#!/usr/bin/env python3
"""scripts 自动化回归测试套件（仅使用 Python 标准库 unittest，临时目录零污染仓库）。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent


def load_script_module(name: str, filename: str):
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check_skill_mod = load_script_module("check_skill_mod", "check-skill.py")
check_docs_mod = load_script_module("check_docs_mod", "check-project-docs.py")
sync_skill_mod = load_script_module("sync_skill_mod", "sync-skill.py")


def write_lf(path: pathlib.Path, content: str) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))
    return path


def run_main(module, argv: list[str]) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        code = module.main(argv)
    return code, stdout_buf.getvalue(), stderr_buf.getvalue()


def copy_repo_skill_subset(dst: pathlib.Path) -> pathlib.Path:
    """动态复制当前仓库的 skill 核心文件到临时目录，不硬编码 references 文件数量。"""
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "SKILL.md", dst / "SKILL.md")
    if (REPO_ROOT / "README.md").is_file():
        shutil.copy2(REPO_ROOT / "README.md", dst / "README.md")
    shutil.copytree(REPO_ROOT / "references", dst / "references")
    shutil.copytree(
        REPO_ROOT / "scripts",
        dst / "scripts",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    return dst


def build_minimal_skill(root: pathlib.Path, body: str | None = None) -> pathlib.Path:
    if body is None:
        body = "# 测试 Skill\n\n请按需阅读 `references/guide.md`。\n"
    write_lf(
        root / "SKILL.md",
        f"---\nname: test-skill\ndescription: 用于测试的最小 skill\n---\n\n{body}",
    )
    write_lf(
        root / "README.md",
        "# Test Skill\n\n参见 `references/guide.md`。\n",
    )
    write_lf(
        root / "references" / "guide.md",
        "# 指南\n\n内容。\n",
    )
    return root


class TestCheckSkill(unittest.TestCase):
    def test_current_repo_passes_dynamically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = copy_repo_skill_subset(pathlib.Path(tmp) / "repo-copy")
            expected_refs = len(list((copy_dir / "references").glob("*.md")))
            code, out, _ = run_main(check_skill_mod, [str(copy_dir)])
            self.assertEqual(code, 0, msg=out)
            self.assertIn(f"references/*.md 文件数: {expected_refs}", out)
            self.assertIn("[PASS]", out)

    def test_over_max_lines_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(pathlib.Path(tmp))
            extra_lines = "\n".join(f"- 条目 {i}" for i in range(15))
            write_lf(
                root / "SKILL.md",
                f"---\nname: test-skill\ndescription: desc\n---\n\n# 标题\n\n`references/guide.md`\n{extra_lines}\n",
            )
            code, out, _ = run_main(check_skill_mod, [str(root), "--max-lines", "12"])
            self.assertEqual(code, 1)
            self.assertIn("[行数超限]", out)

    def test_over_max_chars_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(pathlib.Path(tmp))
            code, out, _ = run_main(check_skill_mod, [str(root), "--max-chars", "40"])
            self.assertEqual(code, 1)
            self.assertIn("[字符超限]", out)

    def test_dense_line_emits_warn_but_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            long_line = "a" * 165
            root = build_minimal_skill(
                pathlib.Path(tmp),
                body=f"# 标题\n\n`references/guide.md`\n\n{long_line}\n",
            )
            code, out, _ = run_main(check_skill_mod, [str(root)])
            self.assertEqual(code, 0, msg=out)
            self.assertIn("[WARN] [单行过密]", out)

    def test_invalid_frontmatter_field_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(pathlib.Path(tmp))
            write_lf(
                root / "SKILL.md",
                "---\nname: test-skill\ndescription: desc\nauthor: illegal\n---\n\n# 标题\n\n`references/guide.md`\n",
            )
            code, out, _ = run_main(check_skill_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[frontmatter] 存在不允许的字段", out)

    def test_skill_broken_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(
                pathlib.Path(tmp),
                body="# 标题\n\n`references/guide.md`\n`references/missing.md`\n",
            )
            code, out, _ = run_main(check_skill_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[断链] SKILL.md 引用的文件不存在: references/missing.md", out)

    def test_readme_broken_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(pathlib.Path(tmp))
            write_lf(root / "README.md", "# README\n\n`references/nope.md`\n")
            code, out, _ = run_main(check_skill_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[断链] README.md 引用的文件不存在: references/nope.md", out)

    def test_orphan_reference_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(pathlib.Path(tmp))
            write_lf(root / "references" / "orphan.md", "# 孤儿文档\n\n未被 SKILL.md 引用。\n")
            code, out, _ = run_main(check_skill_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[未索引] references/orphan.md", out)

    def test_reference_missing_h1_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = build_minimal_skill(pathlib.Path(tmp))
            write_lf(root / "references" / "guide.md", "## 只有二级标题\n\n缺少一级标题。\n")
            code, out, _ = run_main(check_skill_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[缺少标题] references/guide.md", out)


class TestCheckProjectDocs(unittest.TestCase):
    def _write_valid_l2(self, path: pathlib.Path, title: str = "架构文档", extra_lines: int = 0) -> None:
        extra = "\n".join(f"内容行 {i}" for i in range(extra_lines))
        content = (
            "---\n"
            "summary: 一句话摘要\n"
            "when: 修改模块时阅读\n"
            "tags: [arch, core]\n"
            "verified: 2026-12-25\n"
            "---\n\n"
            f"# {title}\n\n"
            "正文。\n"
        )
        if extra:
            content += extra + "\n"
        write_lf(path, content)

    def test_small_project_without_kb_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            write_lf(root / "AGENTS.md", "# AGENTS\n\n简短入口。\n")
            write_lf(root / "docs" / "ai" / "STATE.md", "# STATE\n\n- 下一步：继续开发\n")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 0, msg=out)
            self.assertIn("[PASS]", out)

    def test_full_kb_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(root / "docs" / "ai" / "STATE.md", "# STATE\n\n正常。\n")
            write_lf(
                kb / "INDEX.md",
                "# 知识库总索引\n\n"
                "- overview.md — 总览 — 开场读\n"
                "- [后端索引](backend/INDEX.md) — 后端主题 — 改接口时读\n",
            )
            write_lf(kb / "backend" / "INDEX.md", "# 后端索引\n\n- api.md — 接口约定 — 改 API 时读\n")
            self._write_valid_l2(kb / "overview.md", "系统总览")
            self._write_valid_l2(kb / "backend" / "api.md", "接口约定")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 0, msg=out)
            self.assertIn("[PASS]", out)

    def test_prose_mentioning_nonexistent_changelog_does_not_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(
                kb / "INDEX.md",
                "# 知识库总索引\n\n"
                "说明：历史记录不要放进 CHANGELOG.md，也不要误判文本里的 README.md。\n\n"
                "- guide.md — 开发指南（不要看 CHANGELOG.md） — 开发时读\n",
            )
            self._write_valid_l2(kb / "guide.md", "开发指南")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 0, msg=out)

    def test_index_broken_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(kb / "INDEX.md", "# 索引\n\n- missing.md — 不存在 — 永远\n")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[索引断链]", out)

    def test_unindexed_l2_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(kb / "INDEX.md", "# 索引\n\n- known.md — 已知 — 需要时\n")
            self._write_valid_l2(kb / "known.md")
            self._write_valid_l2(kb / "unlisted.md")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[未收录] kb 文档 docs/ai/kb/unlisted.md", out)

    def test_unindexed_subdir_index_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(kb / "INDEX.md", "# 总索引\n\n暂无子索引。\n")
            write_lf(kb / "sub" / "INDEX.md", "# 子索引\n\n- item.md — 条目 — 时机\n")
            self._write_valid_l2(kb / "sub" / "item.md")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[未收录] 子目录索引 docs/ai/kb/sub/INDEX.md", out)

    def test_l2_missing_field_and_empty_tags_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(
                kb / "INDEX.md",
                "# 索引\n\n- no-verified.md — 缺字段 — 时机\n- empty-tags.md — 空tags — 时机\n",
            )
            write_lf(
                kb / "no-verified.md",
                "---\nsummary: 摘要\nwhen: 何时\ntags: [a]\n---\n\n# 标题\n",
            )
            write_lf(
                kb / "empty-tags.md",
                "---\nsummary: 摘要\nwhen: 何时\ntags: []\nverified: 2026-12-25\n---\n\n# 标题\n",
            )
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[L2头部字段缺失] docs/ai/kb/no-verified.md: 缺少 verified", out)
            self.assertIn("[L2头部字段为空] docs/ai/kb/empty-tags.md: tags 列表为空", out)

    def test_state_over_60_lines_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            lines = "\n".join(f"行 {i}" for i in range(61))
            write_lf(root / "docs" / "ai" / "STATE.md", f"{lines}\n")
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[行数超限] docs/ai/STATE.md", out)

    def test_kb_l2_over_150_lines_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kb = root / "docs" / "ai" / "kb"
            write_lf(kb / "INDEX.md", "# 索引\n\n- long.md — 超长 — 时机\n")
            self._write_valid_l2(kb / "long.md", extra_lines=145)
            code, out, _ = run_main(check_docs_mod, [str(root)])
            self.assertEqual(code, 1)
            self.assertIn("[行数超限] docs/ai/kb/long.md", out)


class TestSyncSkill(unittest.TestCase):
    def _create_source_with_excluded_artifacts(self, src: pathlib.Path) -> pathlib.Path:
        copy_repo_skill_subset(src)
        write_lf(src / "_dev" / "plan.md", "# 内部规划\n")
        write_lf(src / ".git" / "HEAD", "ref: refs/heads/main\n")
        write_lf(src / ".github" / "workflows" / "check.yml", "name: ci\n")
        (src / "scripts" / "__pycache__").mkdir(parents=True, exist_ok=True)
        (src / "scripts" / "__pycache__" / "temp.cpython-312.pyc").write_bytes(b"\x00\x01")
        (src / "scripts" / "legacy.pyo").write_bytes(b"\x00\x02")
        write_lf(src / ".env", "SECRET=123\n")
        write_lf(src / ".env.local", "SECRET=456\n")
        return src

    def test_export_skill_dir_excludes_dev_and_passes_check_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            src = self._create_source_with_excluded_artifacts(tmp_path / "src")
            out_dir = tmp_path / "dist" / "software-dev"

            code, out, err = run_main(
                sync_skill_mod,
                ["--source", str(src), "--format", "skill-dir", "--output", str(out_dir)],
            )
            self.assertEqual(code, 0, msg=f"{out}\n{err}")
            self.assertTrue((out_dir / "SKILL.md").is_file())
            self.assertTrue((out_dir / "README.md").is_file())
            self.assertTrue((out_dir / "references").is_dir())
            self.assertTrue((out_dir / "scripts").is_dir())

            src_refs = sorted(p.name for p in (src / "references").glob("*.md"))
            out_refs = sorted(p.name for p in (out_dir / "references").glob("*.md"))
            self.assertEqual(out_refs, src_refs)

            for excluded in ("_dev", ".git", ".github", ".env", ".env.local", "scripts/__pycache__", "scripts/legacy.pyo"):
                self.assertFalse((out_dir / excluded).exists(), msg=f"不应包含 {excluded}")

            check_code, check_out, _ = run_main(check_skill_mod, [str(out_dir)])
            self.assertEqual(check_code, 0, msg=check_out)

    def test_export_single_file_strips_frontmatter_and_rewrites_refs_lf_no_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            src = copy_repo_skill_subset(tmp_path / "src")
            out_file = tmp_path / "project" / "AGENTS.md"

            code, out, err = run_main(
                sync_skill_mod,
                [
                    "--source",
                    str(src),
                    "--format",
                    "single-file",
                    "--output",
                    str(out_file),
                    "--refs-dir",
                    ".ai/custom/refs",
                ],
            )
            self.assertEqual(code, 0, msg=f"{out}\n{err}")
            raw = out_file.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r", raw)

            text = raw.decode("utf-8")
            self.assertFalse(text.startswith("---"))
            self.assertNotIn("name: software-dev", text)
            self.assertIn("<!-- Generated by scripts/sync-skill.py", text)
            self.assertIn("# 软件开发通用 Skill", text)
            self.assertIn("`.ai/custom/refs/handoff-memory.md`", text)
            self.assertNotIn("`references/handoff-memory.md`", text)

    def test_export_cursor_mdc_with_copy_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            src = copy_repo_skill_subset(tmp_path / "src")
            out_file = tmp_path / "proj" / ".cursor" / "rules" / "software-dev.mdc"

            code, out, err = run_main(
                sync_skill_mod,
                [
                    "--source",
                    str(src),
                    "--format",
                    "cursor-mdc",
                    "--output",
                    str(out_file),
                    "--refs-dir",
                    "../refs",
                    "--copy-refs",
                ],
            )
            self.assertEqual(code, 0, msg=f"{out}\n{err}")
            raw = out_file.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r", raw)

            text = raw.decode("utf-8")
            self.assertTrue(text.startswith("---\ndescription: "))
            self.assertIn("\nglobs:\nalwaysApply: false\n---\n", text)
            self.assertIn("`../refs/knowledge-base.md`", text)

            copied_refs_dir = (out_file.parent / "../refs").resolve()
            src_refs = sorted(p.name for p in (src / "references").glob("*.md"))
            copied_refs = sorted(p.name for p in copied_refs_dir.glob("*.md"))
            self.assertEqual(copied_refs, src_refs)
            for ref in copied_refs_dir.glob("*.md"):
                ref_bytes = ref.read_bytes()
                self.assertFalse(ref_bytes.startswith(b"\xef\xbb\xbf"))
                self.assertNotIn(b"\r", ref_bytes)

    def test_dry_run_creates_no_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            src = copy_repo_skill_subset(tmp_path / "src")
            out_file = tmp_path / "dry" / "AGENTS.md"

            code, out, err = run_main(
                sync_skill_mod,
                [
                    "--source",
                    str(src),
                    "--format",
                    "single-file",
                    "--output",
                    str(out_file),
                    "--copy-refs",
                    "--dry-run",
                ],
            )
            self.assertEqual(code, 0, msg=f"{out}\n{err}")
            self.assertIn("[DRY-RUN]", out)
            self.assertFalse(out_file.exists())
            self.assertFalse((out_file.parent / ".ai").exists())

    def test_conflict_without_force_fails_and_with_force_overwrites(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            src = copy_repo_skill_subset(tmp_path / "src")

            # 1. single-file 冲突与 --force 覆盖
            out_file = tmp_path / "AGENTS.md"
            write_lf(out_file, "existing content\n")

            code, _, err = run_main(
                sync_skill_mod,
                ["--source", str(src), "--format", "single-file", "--output", str(out_file)],
            )
            self.assertEqual(code, 1)
            self.assertIn("--force", err)
            self.assertEqual(out_file.read_text(encoding="utf-8"), "existing content\n")

            code2, _, err2 = run_main(
                sync_skill_mod,
                ["--source", str(src), "--format", "single-file", "--output", str(out_file), "--force"],
            )
            self.assertEqual(code2, 0, msg=err2)
            self.assertIn("# 软件开发通用 Skill", out_file.read_text(encoding="utf-8"))

            # 2. skill-dir 冲突与 --force 清理覆盖
            out_dir = tmp_path / "pkg"
            write_lf(out_dir / "stale.txt", "stale\n")

            code3, _, err3 = run_main(
                sync_skill_mod,
                ["--source", str(src), "--format", "skill-dir", "--output", str(out_dir)],
            )
            self.assertEqual(code3, 1)
            self.assertIn("--force", err3)
            self.assertTrue((out_dir / "stale.txt").exists())

            code4, _, err4 = run_main(
                sync_skill_mod,
                ["--source", str(src), "--format", "skill-dir", "--output", str(out_dir), "--force"],
            )
            self.assertEqual(code4, 0, msg=err4)
            self.assertFalse((out_dir / "stale.txt").exists())
            self.assertTrue((out_dir / "SKILL.md").is_file())

    def test_cli_subprocess_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_file = pathlib.Path(tmp) / "CLAUDE.md"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "sync-skill.py"),
                    "--format",
                    "single-file",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_file.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
