"""Cross-platform installer for scholar-kit AI agent skills (Windows, macOS, Linux)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def build_install_skills_parser(
    prog: str = "scholar-kit install-skills",
) -> argparse.ArgumentParser:
    """Create the argument parser for `scholar-kit install-skills`."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description=(
            "Install or link scholar-kit agent skills globally so they stay "
            "up to date with `git pull` on Windows, macOS, and Linux."
        ),
    )
    parser.add_argument(
        "--target",
        type=Path,
        default=Path.home() / ".gemini" / "config" / "skills",
        help="Destination skills directory (default: ~/.gemini/config/skills).",
    )
    parser.add_argument(
        "--copy",
        action="store_true",
        default=False,
        help="Copy skill directories instead of creating symlinks/junctions.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Replace existing skill directories or links at the destination.",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        default=False,
        help="Remove scholar-kit skill links/copies from the destination directory.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        default=False,
        help="Show current installation/link status without making changes.",
    )
    return parser


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            return bool(is_junction())
        except OSError:
            return False
    return False


def _remove_existing(dest: Path) -> None:
    if _is_link_or_junction(dest):
        if os.name == "nt" and dest.is_dir() and not dest.is_symlink():
            # Windows directory junctions are removed via rmdir without deleting target contents.
            dest.rmdir()
        else:
            dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest)
    elif dest.exists():
        dest.unlink()


def _create_live_link(src: Path, dest: Path) -> str:
    """Link src -> dest using symlinks (macOS/Linux) or junctions/symlinks (Windows)."""
    if os.name == "nt":
        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(dest), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return "junction"
    try:
        os.symlink(src, dest, target_is_directory=True)
        return "symlink"
    except OSError:
        shutil.copytree(src, dest)
        return "copy"


def _discover_repo_skills(repo_root: Path) -> list[Path]:
    skills_root = repo_root / ".agents" / "skills"
    if not skills_root.is_dir():
        return []
    return [
        d for d in sorted(skills_root.iterdir(), key=lambda p: p.name)
        if d.is_dir() and (d / "SKILL.md").is_file()
    ]


def run_install_skills_args(args: argparse.Namespace, *, repo_root: Path | None = None) -> int:
    """Execute `scholar-kit install-skills`."""
    root = repo_root or Path(__file__).resolve().parent.parent
    skills = _discover_repo_skills(root)
    if not skills:
        print(
            f"Error: no skills found under '{root / '.agents' / 'skills'}'. "
            "Run from an editable clone of scholar-kit (`pip install -e .`).",
            file=sys.stderr,
        )
        return 2

    target_dir = args.target.expanduser().resolve()

    if args.status:
        print(f"Target skills directory: {target_dir}")
        for src in skills:
            dest = target_dir / src.name
            if not dest.exists() and not _is_link_or_junction(dest):
                print(f"  - {src.name}: not installed")
            elif _is_link_or_junction(dest):
                try:
                    resolved = dest.resolve()
                    synced = resolved == src.resolve()
                    state = "linked (live)" if synced else f"linked -> {resolved}"
                except OSError:
                    state = "linked (broken)"
                print(f"  - {src.name}: {state}")
            else:
                print(f"  - {src.name}: static copy (will not auto-update on git pull)")
        return 0

    if args.uninstall:
        for src in skills:
            dest = target_dir / src.name
            if dest.exists() or _is_link_or_junction(dest):
                _remove_existing(dest)
                print(f"Removed {src.name} from {target_dir}")
            else:
                print(f"Skipped {src.name} (not present in {target_dir})")
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    for src in skills:
        dest = target_dir / src.name
        if dest.exists() or _is_link_or_junction(dest):
            if _is_link_or_junction(dest) and not args.copy:
                try:
                    if dest.resolve() == src.resolve():
                        print(f"Already linked (live): {src.name} -> {dest}")
                        continue
                except OSError:
                    pass
            if not args.force:
                print(
                    f"Skipped {src.name}: '{dest}' already exists. "
                    "Re-run with --force to replace it."
                )
                continue
            _remove_existing(dest)

        if args.copy:
            shutil.copytree(src, dest)
            print(f"Copied {src.name} -> {dest} (static copy)")
        else:
            mode = _create_live_link(src, dest)
            if mode == "copy":
                print(
                    f"Copied {src.name} -> {dest} "
                    "(fallback copy; live linking was not permitted here)"
                )
            else:
                print(f"Linked ({mode}) {src.name}: {dest} -> {src}")

    return 0
