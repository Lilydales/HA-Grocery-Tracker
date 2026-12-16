"""The automatic release: the script that works out the version and the notes, the release job in the workflow, and the shell steps that publish it.

Nothing here talks to GitHub. The publish step is run for real in bash with a stand-in `gh` that records what it was asked and answers as each test says."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / ".github" / "scripts" / "release.py"
WORKFLOW = ROOT / ".github" / "workflows" / "validate.yaml"
MANIFEST = ROOT / "custom_components" / "grocery_tracker" / "manifest.json"
CHANGELOG = ROOT / "CHANGELOG.md"

spec = importlib.util.spec_from_file_location("release_script", SCRIPT)
release = importlib.util.module_from_spec(spec)
sys.modules["release_script"] = release
spec.loader.exec_module(release)


# ---- the version ----
@pytest.mark.parametrize("version", ["0.2.0", "1.0.0", "10.20.30", "0.3.0b1", "0.3.0a2", "1.2.3rc10"])
def test_a_plain_version_or_a_pre_release_is_accepted(tmp_path, version):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"domain": "x", "version": version}))
    assert release.read_version(manifest) == version


@pytest.mark.parametrize("version", ["", "0.2", "v0.2.0", "0.2.0.1", "0.2.0-beta", "0.2.0b", "1.2.3\nv9.9.9", "0.2.0 ", "latest", " 0.2.0", "0.2.0\n", None, 2, ["0.2.0"], {"a": 1}])
def test_anything_else_is_refused_and_says_what_it_found(tmp_path, version):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": version}))
    with pytest.raises(release.ReleaseError) as caught:
        release.read_version(manifest)
    assert "It has to look like 0.2.1" in str(caught.value)


def test_a_missing_or_broken_manifest_is_a_clear_error(tmp_path):
    with pytest.raises(release.ReleaseError, match="Could not read"):
        release.read_version(tmp_path / "nothing.json")
    (tmp_path / "bad.json").write_text("{not json")
    with pytest.raises(release.ReleaseError, match="Could not read"):
        release.read_version(tmp_path / "bad.json")
    (tmp_path / "list.json").write_text("[1, 2]")
    with pytest.raises(release.ReleaseError, match="It has to look like"):
        release.read_version(tmp_path / "list.json")
    (tmp_path / "none.json").write_text("{}")
    with pytest.raises(release.ReleaseError, match="None"):
        release.read_version(tmp_path / "none.json")


def test_only_a_letter_ending_makes_it_a_pre_release():
    assert [release.is_prerelease(v) for v in ("0.2.0", "1.0.0", "0.3.0b1", "0.3.0a1", "0.3.0rc2")] == [False, False, True, True, True]


# ---- the changelog ----
LOG = """# Changelog

## 0.3.0
Third.

- c

## 0.2.1 - 2026-12-20
Second.

- b

## [0.2.0]
First line.

- a
- a2

### A smaller heading
Still part of 0.2.0.

## 0.2.0b1
A beta.

## v0.1.0
Oldest.
"""


@pytest.mark.parametrize(
    ("version", "expected"),
    [("0.3.0", "Third.\n\n- c"), ("0.2.1", "Second.\n\n- b"), ("0.2.0", "First line.\n\n- a\n- a2\n\n### A smaller heading\nStill part of 0.2.0."), ("0.2.0b1", "A beta."), ("0.1.0", "Oldest.")],
)
def test_the_section_is_what_is_under_that_versions_heading(version, expected):
    assert release.changelog_section(LOG, version) == expected


@pytest.mark.parametrize("version", ["0.4.0", "0.2", "0.3.00", "9.9.9", "0.2.0b2", "1.1.0", "0.1"])
def test_another_version_is_not_found_not_even_a_longer_or_shorter_one(version):
    assert release.changelog_section(LOG, version) is None


def test_a_heading_with_nothing_under_it_is_the_same_as_no_heading():
    assert release.changelog_section("## 1.0.0\n\n## 0.9.0\ntext\n", "1.0.0") is None
    assert release.changelog_section("## 1.0.0\n   \n\n", "1.0.0") is None
    assert release.changelog_section("## 1.0.0", "1.0.0") is None


def test_the_last_section_runs_to_the_end_and_windows_line_endings_work():
    assert release.changelog_section("## 2.0.0\r\nlast\r\n- x\r\n", "2.0.0") == "last\n- x"
    assert release.changelog_section("# Changelog\r\n\r\n## 2.0.0\r\nnotes\r\n\r\n## 1.0.0\r\nold\r\n", "2.0.0") == "notes"


def test_a_dot_in_the_version_is_a_dot_and_not_any_character():
    assert release.changelog_section("## 0x2x0\ntext\n", "0.2.0") is None


def test_notes_end_with_one_line_break_and_are_cut_when_too_long():
    assert release.release_notes("short") == "short\n"
    long = release.release_notes("x" * (release.MAX_NOTES + 500))
    assert len(long) < release.MAX_NOTES + 200 and long.endswith("The rest is in CHANGELOG.md.)\n")
    assert len(release.release_notes("y" * release.MAX_NOTES)) == release.MAX_NOTES + 1


# ---- the script as the workflow runs it ----
def files(tmp_path, version="0.2.1", log=LOG):
    manifest, changelog = tmp_path / "manifest.json", tmp_path / "CHANGELOG.md"
    manifest.write_text(json.dumps({"version": version}))
    changelog.write_text(log)
    return manifest, changelog, tmp_path / "notes.md"


def run_script(tmp_path, version="0.2.1", log=LOG, output=True):
    manifest, changelog, notes = files(tmp_path, version, log)
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"}
    out = tmp_path / "github_output"
    if output:
        env["GITHUB_OUTPUT"] = str(out)
    done = subprocess.run([sys.executable, str(SCRIPT), "--manifest", str(manifest), "--changelog", str(changelog), "--notes", str(notes)], capture_output=True, text=True, env=env)
    return done, notes, out


def test_a_release_gets_its_version_tag_and_notes(tmp_path):
    done, notes, out = run_script(tmp_path, "0.2.1")
    assert done.returncode == 0, done.stderr
    assert notes.read_text() == "Second.\n\n- b\n"
    assert out.read_text().splitlines() == ["version=0.2.1", "tag=v0.2.1", "prerelease=false"]
    assert "Version 0.2.1 -> tag v0.2.1 (a release)." in done.stdout


def test_a_beta_is_a_pre_release(tmp_path):
    done, notes, out = run_script(tmp_path, "0.2.0b1")
    assert done.returncode == 0 and "prerelease=true" in out.read_text().splitlines() and "(a pre-release)" in done.stdout


def test_it_works_without_a_github_output_file(tmp_path):
    done, notes, _ = run_script(tmp_path, "0.3.0", output=False)
    assert done.returncode == 0 and notes.exists()


def test_a_version_with_no_changelog_entry_stops_before_anything_is_made(tmp_path):
    done, notes, out = run_script(tmp_path, "0.4.0")
    assert done.returncode == 1
    assert '::error title=No release::' in done.stdout and 'has no "## 0.4.0" section' in done.stdout
    assert not notes.exists() and not out.exists()                                        # nothing for a later step to publish


def test_a_bad_version_stops_the_release_the_same_way(tmp_path):
    done, notes, out = run_script(tmp_path, "v0.2.1")
    assert done.returncode == 1 and "It has to look like 0.2.1" in done.stdout and not notes.exists() and not out.exists()


def test_a_missing_changelog_is_a_clear_error(tmp_path):
    manifest, changelog, notes = files(tmp_path)
    changelog.unlink()
    assert release.main(["--manifest", str(manifest), "--changelog", str(changelog), "--notes", str(notes)]) == 1


# ---- this repository, as it is now ----
def test_the_version_in_the_manifest_has_a_changelog_entry_so_the_next_release_can_be_made():
    """Fails in a pull request when the version was changed but the changelog was not, long before anything is merged."""
    version = release.read_version(MANIFEST)
    body = release.changelog_section(CHANGELOG.read_text(encoding="utf-8"), version)
    assert body, f'CHANGELOG.md needs a "## {version}" section with something under it: it becomes the release notes'


def test_the_manifest_version_is_one_hacs_and_home_assistant_both_read():
    assert release.VERSION.fullmatch(json.loads(MANIFEST.read_text())["version"])


# ---- the workflow ----
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def triggers(flow):
    return flow.get("on") or flow.get(True)                                               # YAML 1.1 reads a bare "on" as true


def step(job, name):
    return next(s for s in job["steps"] if s.get("name", "").startswith(name))


def test_the_three_jobs_that_were_there_are_still_there_and_unchanged():
    jobs = workflow()["jobs"]
    assert {"hacs", "hassfest", "tests", "release"} <= set(jobs)
    assert [s.get("run") for s in jobs["tests"]["steps"] if "run" in s] == ["pip install -r requirements_test.txt", "pytest"]
    assert jobs["hacs"]["steps"][1]["uses"] == "hacs/action@main" and jobs["hassfest"]["steps"][1]["uses"] == "home-assistant/actions/hassfest@master"
    assert [s["uses"] for s in jobs["tests"]["steps"] if "uses" in s] == ["actions/checkout@v4", "actions/setup-python@v5"]


def test_it_still_runs_on_every_push_pull_request_and_weekly_and_can_be_started_by_hand():
    on = triggers(workflow())
    assert set(on) == {"push", "pull_request", "schedule", "workflow_dispatch"}
    assert on["schedule"] == [{"cron": "0 5 * * 1"}]


def test_the_release_waits_for_the_tests_and_only_runs_on_main_for_a_push_or_a_hand_start():
    job = workflow()["jobs"]["release"]
    assert job["needs"] == "tests"
    condition = job["if"]
    assert "github.ref == 'refs/heads/main'" in condition
    assert "github.event_name == 'push'" in condition and "github.event_name == 'workflow_dispatch'" in condition
    assert "pull_request" not in condition and "schedule" not in condition


def test_only_the_release_job_can_write_and_it_cannot_run_twice_at_once():
    flow = workflow()
    assert "permissions" not in flow                                                       # the other jobs keep the permissions they had
    for name in ("hacs", "hassfest", "tests"):
        assert "permissions" not in flow["jobs"][name]
    job = flow["jobs"]["release"]
    assert job["permissions"] == {"contents": "write"}
    assert job["concurrency"] == {"group": "release", "cancel-in-progress": False}        # a second run waits, it does not cancel a release half made


def test_nothing_from_a_step_is_written_into_a_script_where_it_could_run_as_code():
    job = workflow()["jobs"]["release"]
    for each in job["steps"]:
        assert "${{" not in each.get("run", ""), each.get("name")                          # values go in through env, and are quoted in the script
    env = step(job, "Publish")["env"]
    assert env["TAG"] == "${{ steps.version.outputs.tag }}" and env["PRERELEASE"] == "${{ steps.version.outputs.prerelease }}"
    assert env["GH_TOKEN"] == "${{ github.token }}"


def test_the_script_step_is_the_one_that_writes_the_notes_the_next_step_publishes():
    job = workflow()["jobs"]["release"]
    first = step(job, "Read the version")
    assert first["id"] == "version" and ".github/scripts/release.py" in first["run"]
    assert "--notes release_notes.md" in first["run"] and "--notes-file release_notes.md" in step(job, "Publish")["run"]
    assert "--manifest custom_components/grocery_tracker/manifest.json" in first["run"] and "--changelog CHANGELOG.md" in first["run"]
    assert (ROOT / "custom_components" / "grocery_tracker" / "manifest.json").exists() and SCRIPT.exists()


def test_the_publish_step_stops_on_the_first_error():
    assert step(workflow()["jobs"]["release"], "Publish")["run"].lstrip().startswith("set -euo pipefail")


# ---- the publish step, run for real in bash ----
STUB = """#!/bin/sh
echo "gh $*" >> "$GH_LOG"
case "$1" in
  release)
    case "$2" in
      view) [ "$FAKE_RELEASE" = "yes" ] && exit 0; echo "release not found" >&2; exit 1 ;;
      create) [ "$FAKE_CREATE_FAILS" = "yes" ] && { echo "HTTP 403: Resource not accessible by integration" >&2; exit 1; }; exit 0 ;;
    esac ;;
  api) [ "$FAKE_TAG" = "yes" ] && exit 0; echo "Not Found (HTTP 404)" >&2; exit 1 ;;
esac
exit 0
"""


def publish(tmp_path, *, tag="v0.2.1", prerelease="false", release_exists=False, tag_exists=False, create_fails=False):
    if sys.platform == "win32" or shutil.which("bash") is None:
        pytest.skip("these run the publish step in bash with a stand-in gh, so they need Linux or macOS (the workflow itself runs on ubuntu)")
    (tmp_path / "bin").mkdir(exist_ok=True)
    gh = tmp_path / "bin" / "gh"
    gh.write_text(STUB)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    script = tmp_path / "publish.sh"
    script.write_text(step(workflow()["jobs"]["release"], "Publish")["run"])
    (tmp_path / "release_notes.md").write_text("Notes.\n")
    log = tmp_path / "gh.log"
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}", "GH_LOG": str(log), "TAG": tag, "PRERELEASE": prerelease, "GITHUB_SHA": "abc123def456",
           "GITHUB_REPOSITORY": "Lilydales/HA-Grocery-Tracker", "FAKE_RELEASE": "yes" if release_exists else "no", "FAKE_TAG": "yes" if tag_exists else "no",
           "FAKE_CREATE_FAILS": "yes" if create_fails else "no"}
    done = subprocess.run(["bash", "-e", str(script)], cwd=tmp_path, env=env, capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    return done, calls


def test_a_version_that_has_no_release_gets_its_tag_and_release_at_the_commit_that_was_tested(tmp_path):
    done, calls = publish(tmp_path)
    assert done.returncode == 0, done.stderr
    assert calls == ["gh release view v0.2.1", "gh api repos/Lilydales/HA-Grocery-Tracker/git/ref/tags/v0.2.1",
                     "gh release create v0.2.1 --target abc123def456 --title 0.2.1 --notes-file release_notes.md --latest"]
    assert "Creating the tag v0.2.1 at abc123def456" in done.stdout


def test_a_version_that_already_has_a_release_does_nothing_at_all(tmp_path):
    done, calls = publish(tmp_path, release_exists=True)
    assert done.returncode == 0 and calls == ["gh release view v0.2.1"]
    assert "already exists. Nothing to do." in done.stdout


def test_a_tag_that_was_made_by_hand_without_a_release_gets_a_release_for_that_tag_not_a_new_tag(tmp_path):
    done, calls = publish(tmp_path, tag_exists=True)
    assert done.returncode == 0, done.stderr
    assert calls[-1] == "gh release create v0.2.1 --verify-tag --title 0.2.1 --notes-file release_notes.md --latest"
    assert "--target" not in calls[-1] and "exists without a release" in done.stdout


def test_a_pre_release_is_marked_so_and_never_becomes_the_latest(tmp_path):
    done, calls = publish(tmp_path, tag="v0.3.0b1", prerelease="true")
    assert done.returncode == 0 and calls[-1].endswith("--title 0.3.0b1 --notes-file release_notes.md --prerelease") and "--latest" not in calls[-1]


def test_a_release_that_cannot_be_created_fails_the_step_and_says_why(tmp_path):
    done, calls = publish(tmp_path, create_fails=True)
    assert done.returncode == 1 and "Resource not accessible by integration" in done.stderr
    assert calls[-1].startswith("gh release create")


def test_a_tag_with_odd_characters_is_passed_as_one_word_and_never_run(tmp_path):
    marker = tmp_path / "pwned"
    done, calls = publish(tmp_path, tag=f"v1.0.0; touch {marker}")
    assert done.returncode == 0 and not marker.exists()
    assert calls[-1].startswith("gh release create v1.0.0; touch ")                         # one argument, as text
