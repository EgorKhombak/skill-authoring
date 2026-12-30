#!/usr/bin/env python3
"""Install Skill Authoring from a local checkout."""

import argparse
import filecmp
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
SKILL = "skill-authoring"
SUBAGENTS = ("skill-authoring-implementer", "skill-review-gate")


def installation_files(client: str, project: Path | None) -> list[tuple[Path, Path]]:
    if project is None:
        home = Path.home()
        codex_skill_root = home / ".agents" / "skills"
        codex_root = Path(os.environ.get("CODEX_HOME") or home / ".codex")
        xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        opencode_root = xdg_config / "opencode"
    else:
        codex_skill_root = project / ".agents" / "skills"
        codex_root = project / ".codex"
        opencode_root = project / ".opencode"

    files = []
    skill = ROOT / "skills" / SKILL
    agents = ROOT / "agents"
    if client in ("opencode", "both"):
        files.append((skill, opencode_root / "skills" / SKILL))
        for name in (SKILL, *SUBAGENTS):
            filename = f"{name}.md"
            files.append((agents / filename, opencode_root / "agents" / filename))
    if client in ("codex", "both"):
        files.append((skill, codex_skill_root / SKILL))
        for name in SUBAGENTS:
            filename = f"{name}.toml"
            files.append((agents / "codex" / filename, codex_root / "agents" / filename))
    return files


def identical(source: Path, destination: Path) -> bool:
    if destination.is_symlink():
        return False
    if source.is_dir() and destination.is_dir():
        children = {child.name for child in source.iterdir()}
        return children == {child.name for child in destination.iterdir()} and all(
            identical(source / name, destination / name) for name in children
        )
    return source.is_file() and destination.is_file() and filecmp.cmp(
        source, destination, shallow=False
    )


def install(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Stage on the same filesystem so readers see a complete file or bundle.
    with TemporaryDirectory(prefix=".skill-authoring-", dir=destination.parent) as staging:
        staged = Path(staging) / destination.name
        if source.is_dir():
            shutil.copytree(source, staged)
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(f"Destination appeared during installation: {destination}")
            staged.rename(destination)
        else:
            shutil.copy2(source, staged)
            os.link(staged, destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=("opencode", "codex", "both"))
    parser.add_argument(
        "--project", type=Path, metavar="DIR",
        help="install in an existing project directory (default: user-wide)",
    )
    args = parser.parse_args()
    project = args.project.expanduser().resolve() if args.project is not None else None
    if project is not None and not project.is_dir():
        parser.error(f"project directory does not exist: {project}")

    files = installation_files(args.client, project)
    pending = []
    conflicts = []
    try:
        for source, destination in files:
            entry = source / "SKILL.md" if source.is_dir() else source
            if not entry.is_file():
                raise FileNotFoundError(f"Missing checkout file: {entry}")
            if destination.exists() or destination.is_symlink():
                if not identical(source, destination):
                    conflicts.append(destination)
            else:
                pending.append((source, destination))
        if conflicts:
            print("Existing paths differ from this checkout. Move them aside and retry:", file=sys.stderr)
            for destination in conflicts:
                print(f"  {destination}", file=sys.stderr)
            return 1

        for source, destination in files:
            if (source, destination) in pending:
                install(source, destination)
                print(f"Installed {destination}")
            else:
                print(f"Already installed {destination}")
    except OSError as error:
        print(f"Installation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
