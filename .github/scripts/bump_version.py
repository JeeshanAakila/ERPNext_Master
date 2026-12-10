#!/usr/bin/env python3
"""Automatic semantic version bumper for sl_bank_reconciliation."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path
from typing import Iterable, Optional, Tuple

DEFAULT_INIT_PATH = "sl_bank_reconciliation/__init__.py"
VERSION_ASSIGN_RE = re.compile(r"""^(__version__\s*=\s*['"])([^'"]+)(['"].*)$""", re.MULTILINE)
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:[+-].*)?$")
BREAKING_PREFIX_RE = re.compile(r"^[a-z]+(?:\([^)]+\))?!:", re.IGNORECASE | re.MULTILINE)
FEAT_PREFIX_RE = re.compile(r"^feat(?:\([^)]+\))?:", re.IGNORECASE | re.MULTILINE)
SKIP_COMMIT_RE = re.compile(r"^(?:chore\(release\): bump version\b|.*\[skip bump\])", re.IGNORECASE)


def extract_version(source: str) -> str:
	"""Return the __version__ value from Python module source, or empty string."""
	match = VERSION_ASSIGN_RE.search(source or "")
	return match.group(2).strip() if match else ""


def parse_semver(version: str) -> Tuple[int, int, int]:
	"""Parse a semantic version string into (major, minor, patch)."""
	match = SEMVER_RE.match((version or "").strip())
	if not match:
		raise ValueError(f"Unsupported version format: {version!r}")
	major = int(match.group(1))
	minor = int(match.group(2))
	patch = int(match.group(3) or 0)
	return major, minor, patch


def compute_next_version(current: str, level: str) -> str:
	"""Increment current version according to bump level ('patch', 'minor', or 'major')."""
	major, minor, patch = parse_semver(current)
	if level == "major":
		return f"{major + 1}.0.0"
	if level == "minor":
		return f"{major}.{minor + 1}.0"
	if level == "patch":
		return f"{major}.{minor}.{patch + 1}"
	raise ValueError(f"Invalid bump level: {level!r}")


def classify_bump(messages: Iterable[str]) -> str:
	"""Determine semver bump level from commit messages ('major', 'minor', or 'patch')."""
	relevant = [msg.strip() for msg in messages if msg and not SKIP_COMMIT_RE.search(msg.strip())]
	for msg in relevant:
		if "BREAKING CHANGE" in msg or "[major]" in msg.lower() or BREAKING_PREFIX_RE.search(msg):
			return "major"
	for msg in relevant:
		if FEAT_PREFIX_RE.search(msg) or "[minor]" in msg.lower():
			return "minor"
	return "patch"


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
	return subprocess.run(
		["git", *args],
		cwd=str(cwd),
		capture_output=True,
		text=True,
		check=False,
	)


def _is_zero_sha(sha: Optional[str]) -> bool:
	cleaned = (sha or "").strip()
	return not cleaned or set(cleaned) == {"0"}


def already_bumped_in_range(repo_root: Path, init_rel_path: str, before_sha: Optional[str], head_sha: str) -> bool:
	"""Return True when __version__ was already changed manually in before_sha..head_sha."""
	if _is_zero_sha(before_sha):
		return False
	rel = init_rel_path.replace("\\", "/")
	prev_res = _run_git(["show", f"{before_sha}:{rel}"], repo_root)
	curr_res = _run_git(["show", f"{head_sha}:{rel}"], repo_root)
	if prev_res.returncode != 0 or curr_res.returncode != 0:
		return False
	prev_ver = extract_version(prev_res.stdout)
	curr_ver = extract_version(curr_res.stdout)
	return bool(prev_ver and curr_ver and prev_ver != curr_ver)


def read_commit_messages(repo_root: Path, before_sha: Optional[str], head_sha: str) -> list[str]:
	"""Return individual commit messages in before_sha..head_sha (fallback: head commit)."""
	if not _is_zero_sha(before_sha):
		log_res = _run_git(["log", "--format=%B%x00", f"{before_sha}..{head_sha}"], repo_root)
		if log_res.returncode == 0 and log_res.stdout.strip():
			return [entry.strip() for entry in log_res.stdout.split("\x00") if entry.strip()]
	single_res = _run_git(["log", "-1", "--format=%B", head_sha], repo_root)
	if single_res.returncode == 0 and single_res.stdout.strip():
		return [single_res.stdout.strip()]
	return []


def update_init_version(init_file: Path, new_version: str) -> str:
	"""Rewrite __version__ in init_file and return the previous version."""
	content = init_file.read_text(encoding="utf-8")
	match = VERSION_ASSIGN_RE.search(content)
	if not match:
		raise ValueError(f"Could not find __version__ assignment in {init_file}")
	old_version = match.group(2).strip()
	updated = VERSION_ASSIGN_RE.sub(lambda m: f"{m.group(1)}{new_version}{m.group(3)}", content, count=1)
	init_file.write_text(updated, encoding="utf-8")
	return old_version


def _write_github_output(outputs: dict[str, str]) -> None:
	output_path = os.environ.get("GITHUB_OUTPUT")
	if not output_path:
		return
	with open(output_path, "a", encoding="utf-8") as fh:
		for key, val in outputs.items():
			fh.write(f"{key}={val}\n")


def main(argv: Optional[list[str]] = None) -> int:
	parser = argparse.ArgumentParser(description="Bump __version__ for sl_bank_reconciliation.")
	parser.add_argument("--repo-root", default=".", help="Path to repository root.")
	parser.add_argument("--init-file", default=DEFAULT_INIT_PATH, help="Relative path to __init__.py.")
	parser.add_argument("--before", default="", help="Base commit SHA before push.")
	parser.add_argument("--head", default="HEAD", help="Head commit SHA.")
	parser.add_argument(
		"--bump",
		default="auto",
		choices=("auto", "patch", "minor", "major"),
		help="Version bump mode.",
	)
	args = parser.parse_args(argv)

	repo_root = Path(args.repo_root).resolve()
	init_file = repo_root / args.init_file
	if not init_file.is_file():
		raise FileNotFoundError(f"Init file not found: {init_file}")

	current_version = extract_version(init_file.read_text(encoding="utf-8"))
	if not current_version:
		raise ValueError(f"__version__ not found in {init_file}")

	if args.bump == "auto" and already_bumped_in_range(repo_root, args.init_file, args.before, args.head):
		_write_github_output(
			{"bumped": "false", "old_version": current_version, "new_version": current_version, "bump_level": "none"}
		)
		print(f"Version already updated manually ({current_version}); skipping auto-bump.")
		return 0

	if args.bump == "auto":
		messages = read_commit_messages(repo_root, args.before, args.head)
		level = classify_bump(messages)
	else:
		level = args.bump

	next_version = compute_next_version(current_version, level)
	update_init_version(init_file, next_version)
	_write_github_output(
		{"bumped": "true", "old_version": current_version, "new_version": next_version, "bump_level": level}
	)
	print(f"Bumped version ({level}): {current_version} -> {next_version}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
