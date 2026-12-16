#!/usr/bin/env python3
"""Works out what an automatic GitHub release needs: the version, the tag and the release notes.

The release job in .github/workflows/validate.yaml runs this on every push to main, after the tests pass. The version is the one in the integration's manifest.json, and
the notes are that version's section of CHANGELOG.md. The job then publishes a release with the tag v<version> if there is not one yet, so a push that does not change the
version does nothing.

HACS shows the tag of the latest GitHub release as the integration's version, and falls back to a commit hash when there is no release. So to ship a new version:
  1. change "version" in custom_components/grocery_tracker/manifest.json (for example 0.2.0 -> 0.2.1);
  2. add a "## 0.2.1" section at the top of CHANGELOG.md, which becomes the release notes shown in Home Assistant's update window;
  3. merge to main. The release is published when the tests pass.
A version ending in a, b or rc and a number (0.3.0b1) is published as a pre-release.

It prints what it decided, writes version, tag and prerelease to $GITHUB_OUTPUT when that is set, and writes the notes to the file given by --notes. It only reads the two
files it is given. It exits with 1 and a message when the version or the changelog is not usable, which stops the release before anything is created.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)((?:a|b|rc)\d+)?$")
MAX_NOTES = 100_000                      # GitHub accepts up to 125,000 characters in a release's notes
CUT_NOTE = "\n\n(The notes were cut here. The rest is in CHANGELOG.md.)"


class ReleaseError(Exception):
    """Something that has to be fixed before a release can be made. The message says what."""


def read_version(manifest: Path) -> str:
    """The version in manifest.json, as long as it is a plain X.Y.Z (optionally with a pre-release ending such as b1)."""
    try:
        data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ReleaseError(f"Could not read {manifest}: {err}") from err
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ReleaseError(f'The version in {manifest} is {version!r}. It has to look like 0.2.1 (or 0.3.0b1 for a pre-release).')
    return version


def is_prerelease(version: str) -> bool:
    found = VERSION.fullmatch(version)
    return bool(found and found.group(4))


def changelog_section(text: str, version: str) -> str | None:
    """What is written under this version's "## X.Y.Z" heading, up to the next "## " heading, or None when there is no such heading or nothing under it.
    The heading may also be written "## v0.2.1", "## [0.2.1]" or "## 0.2.1 - 2026-12-17"; "## 0.2.1b1" is not "## 0.2.1"."""
    heading = re.compile(r"^##\s+\[?v?" + re.escape(version) + r"\]?(?:\s.*)?$")
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if heading.match(line.rstrip())), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^##\s", lines[i])), len(lines))
    body = "\n".join(lines[start + 1:end]).strip()
    return body or None


def release_notes(body: str) -> str:
    """The notes as they are published: the section, cut if it is longer than GitHub allows."""
    if len(body) > MAX_NOTES:
        body = body[:MAX_NOTES].rstrip() + CUT_NOTE
    return body + "\n"


def write_outputs(values: dict[str, str]) -> None:
    """Hand the values to the workflow's next step. Every value was checked above, so none can hold a line break."""
    target = os.environ.get("GITHUB_OUTPUT")
    if not target:
        return
    with open(target, "a", encoding="utf-8") as out:
        for key, value in values.items():
            out.write(f"{key}={value}\n")


def run(manifest: Path, changelog: Path, notes: Path) -> dict[str, str]:
    version = read_version(manifest)
    try:
        text = Path(changelog).read_text(encoding="utf-8")
    except OSError as err:
        raise ReleaseError(f"Could not read {changelog}: {err}") from err
    body = changelog_section(text, version)
    if body is None:
        raise ReleaseError(f'{changelog} has no "## {version}" section with something under it. Add one (it becomes the release notes), then push again or re-run the workflow.')
    Path(notes).write_text(release_notes(body), encoding="utf-8")
    return {"version": version, "tag": f"v{version}", "prerelease": "true" if is_prerelease(version) else "false"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Work out the version, tag and release notes for an automatic release.")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--changelog", required=True, type=Path)
    parser.add_argument("--notes", required=True, type=Path, help="where to write the release notes")
    args = parser.parse_args(argv)
    try:
        values = run(args.manifest, args.changelog, args.notes)
    except ReleaseError as err:
        print(f"::error title=No release::{err}")
        print(f"No release: {err}", file=sys.stderr)
        return 1
    write_outputs(values)
    kind = "a pre-release" if values["prerelease"] == "true" else "a release"
    print(f"Version {values['version']} -> tag {values['tag']} ({kind}). Notes written to {args.notes}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
