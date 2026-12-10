#!/usr/bin/env python3
"""Unit tests for .github/scripts/bump_version.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
	sys.path.insert(0, str(SCRIPT_DIR))

import bump_version  # noqa: E402


class TestBumpVersion(unittest.TestCase):
	def test_classify_bump_rules(self) -> None:
		self.assertEqual(bump_version.classify_bump(["fix: resolve date format"]), "patch")
		self.assertEqual(bump_version.classify_bump(["Update bank parser rules"]), "patch")
		self.assertEqual(bump_version.classify_bump(["feat: add HNB MT940 parser"]), "minor")
		self.assertEqual(bump_version.classify_bump(["feat(parser): support new format"]), "minor")
		self.assertEqual(bump_version.classify_bump(["fix: minor tweak", "feat!: change schema"]), "major")
		self.assertEqual(
			bump_version.classify_bump(["chore: clean up\n\nBREAKING CHANGE: drop v1 API"]),
			"major",
		)
		self.assertEqual(
			bump_version.classify_bump(["chore(release): bump version to 0.0.2 [skip ci]", "fix: ok"]),
			"patch",
		)

	def test_compute_next_version(self) -> None:
		self.assertEqual(bump_version.compute_next_version("0.0.1", "patch"), "0.0.2")
		self.assertEqual(bump_version.compute_next_version("0.0.9", "minor"), "0.1.0")
		self.assertEqual(bump_version.compute_next_version("0.4.2", "major"), "1.0.0")
		with self.assertRaises(ValueError):
			bump_version.compute_next_version("invalid", "patch")

	def test_update_init_version_preserves_quotes(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			init_path = Path(tmp) / "__init__.py"
			init_path.write_text('__version__ = "0.0.1"\n', encoding="utf-8")
			old = bump_version.update_init_version(init_path, "0.0.2")
			self.assertEqual(old, "0.0.1")
			self.assertEqual(init_path.read_text(encoding="utf-8"), '__version__ = "0.0.2"\n')

	def test_cli_skips_when_manual_bump_already_present_in_git_range(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			repo = Path(tmp)
			subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
			subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
			subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)

			pkg = repo / "sl_bank_reconciliation"
			pkg.mkdir()
			init_file = pkg / "__init__.py"
			init_file.write_text('__version__ = "0.0.1"\n', encoding="utf-8")
			subprocess.run(["git", "add", "."], cwd=repo, check=True)
			subprocess.run(["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True)
			base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

			# Case 1: feature commit without changing __version__ -> bumps 0.0.1 -> 0.1.0
			(pkg / "feature.py").write_text("VALUE = 1\n", encoding="utf-8")
			subprocess.run(["git", "add", "."], cwd=repo, check=True)
			subprocess.run(
				["git", "commit", "-m", "feat: add reconciliation summary"],
				cwd=repo,
				check=True,
				capture_output=True,
			)
			head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

			rc = bump_version.main(
				["--repo-root", str(repo), "--before", base_sha, "--head", head_sha, "--bump", "auto"]
			)
			self.assertEqual(rc, 0)
			self.assertEqual(bump_version.extract_version(init_file.read_text(encoding="utf-8")), "0.1.0")

			# Commit bumped version, then make manual bump commit -> script should skip
			subprocess.run(["git", "add", "."], cwd=repo, check=True)
			subprocess.run(
				["git", "commit", "-m", "chore(release): bump version to 0.1.0 [skip ci]"],
				cwd=repo,
				check=True,
				capture_output=True,
			)
			pre_manual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
			init_file.write_text('__version__ = "0.2.0"\n', encoding="utf-8")
			subprocess.run(["git", "add", "."], cwd=repo, check=True)
			subprocess.run(["git", "commit", "-m", "feat: manual release"], cwd=repo, check=True, capture_output=True)
			post_manual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

			rc2 = bump_version.main(
				["--repo-root", str(repo), "--before", pre_manual, "--head", post_manual, "--bump", "auto"]
			)
			self.assertEqual(rc2, 0)
			self.assertEqual(bump_version.extract_version(init_file.read_text(encoding="utf-8")), "0.2.0")


if __name__ == "__main__":
	unittest.main()
