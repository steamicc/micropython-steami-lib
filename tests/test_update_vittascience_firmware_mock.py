"""Mock tests for scripts/update_vittascience_firmware.py and its workflow."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update_vittascience_firmware as bot  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "update-vittascience-firmware.yml"

SAMPLE_INIT_JS = """//simulator
const SIMULATOR_DEFAULT_BOARD = INTERFACE_BOARDS[BOARD_DEFAULT];
//firmware
const STEAMI_FIRMWARE_VERSION = "v0.62.2";
const STEAMI_FIRMWARE_FILE = "steami-micropython-firmware-v0.62.2.bin";
//serial
const SERIAL_OPTIONS = {};
"""


class FakeRunner:
    """Simulates gh and git commands for sync_vittascience_firmware()."""

    def __init__(
        self,
        *,
        release_tag="v0.63.0",
        release_assets=None,
        existing_prs=None,
        pr_commit_emails=None,
        init_js=SAMPLE_INIT_JS,
        existing_fw_files=("steami-micropython-firmware-v0.62.2.bin",),
        firmware_payload=b"\x01\x02\x03\x04STEAMI",
        fork_branch_sha="",
    ):
        self.release_tag = release_tag
        self.release_assets = (
            release_assets
            if release_assets is not None
            else [f"steami-micropython-firmware-{release_tag}.bin"]
        )
        self.existing_prs = list(existing_prs or [])
        self.pr_commit_emails = dict(pr_commit_emails or {})
        self.init_js = init_js
        self.existing_fw_files = tuple(existing_fw_files)
        self.firmware_payload = firmware_payload
        self.fork_branch_sha = fork_branch_sha
        self.calls = []
        self.closed_prs = []
        self.created_pr = None

    def run(self, args, cwd=None, env=None):
        self.calls.append((list(args), str(cwd) if cwd else None, dict(env or {})))
        if args[:2] == ["gh", "api"] and "/releases/" in args[2]:
            payload = {
                "tag_name": self.release_tag,
                "draft": False,
                "assets": [{"name": name} for name in self.release_assets],
            }
            return bot.Result(0, json.dumps(payload))

        if args[:3] == ["gh", "pr", "list"]:
            return bot.Result(0, json.dumps(self.existing_prs))

        if args[:3] == ["gh", "release", "download"]:
            out_dir = Path(args[args.index("--dir") + 1])
            asset = args[args.index("--pattern") + 1]
            (out_dir / asset).write_bytes(self.firmware_payload)
            return bot.Result(0)

        if args[:2] == ["git", "clone"]:
            target = Path(args[-1])
            init_path = target / bot.INIT_JS_REL
            init_path.parent.mkdir(parents=True, exist_ok=True)
            init_path.write_text(self.init_js, encoding="utf-8")
            fw_dir = target / bot.FIRMWARE_DIR_REL
            fw_dir.mkdir(parents=True, exist_ok=True)
            for fname in self.existing_fw_files:
                (fw_dir / fname).write_bytes(b"old")
            return bot.Result(0)

        if args[0] == "git" and "ls-remote" in args:
            if self.fork_branch_sha:
                ref = args[-1]
                return bot.Result(0, f"{self.fork_branch_sha}\t{ref}\n")
            return bot.Result(0, "")

        if args[0] == "git":
            return bot.Result(0)

        if args[:3] == ["gh", "pr", "create"]:
            self.created_pr = {
                "title": args[args.index("--title") + 1],
                "body": args[args.index("--body") + 1],
                "base": args[args.index("--base") + 1],
                "head": args[args.index("--head") + 1],
                "repo": args[args.index("--repo") + 1],
            }
            return bot.Result(0, "https://github.com/vittascience/interfaces/pull/999\n")

        if args[:2] == ["gh", "api"] and "/commits" in args[2]:
            pr_num = int(args[2].split("/pulls/")[1].split("/")[0])
            return bot.Result(0, json.dumps(self.pr_commit_emails.get(pr_num, [])))

        if args[:3] == ["gh", "pr", "close"]:
            self.closed_prs.append(int(args[3]))
            return bot.Result(0)

        raise AssertionError(f"Unexpected command: {args}")


def _base_env(**extra):
    env = {
        "FORK_TOKEN": "app-fork-token",
        "UPSTREAM_PR_TOKEN": "pat-upstream-token",
        "ROBOT_GIT_NAME": "STeaMi Bot",
        "ROBOT_GIT_EMAIL": "bot@steami.cc",
    }
    env.update(extra)
    return env


def test_parse_version_and_branch_helpers():
    assert bot.parse_version("v0.62.2") == (0, 62, 2)
    assert bot.parse_version("v0.62.10") > bot.parse_version("v0.62.2")
    assert bot.branch_for_tag("v0.62.2") == "chore/steami-firmware-v0-62-2"
    assert bot.tag_from_branch("chore/steami-firmware-v0-62-2") == "v0.62.2"
    assert bot.tag_from_branch("feat/other-branch") is None
    assert bot.firmware_filename("v0.62.2") == "steami-micropython-firmware-v0.62.2.bin"

    with pytest.raises(bot.BotError):
        bot.parse_version("0.62.2")


def test_update_init_js_replaces_both_constants():
    updated = bot.update_init_js(
        SAMPLE_INIT_JS, "v0.63.0", "steami-micropython-firmware-v0.63.0.bin"
    )
    assert 'const STEAMI_FIRMWARE_VERSION = "v0.63.0";' in updated
    assert 'const STEAMI_FIRMWARE_FILE = "steami-micropython-firmware-v0.63.0.bin";' in updated
    assert bot.extract_pinned_version(updated) == "v0.63.0"


def test_update_init_js_fails_when_constant_missing():
    with pytest.raises(bot.BotError, match="STEAMI_FIRMWARE_VERSION"):
        bot.update_init_js('const STEAMI_FIRMWARE_FILE = "x.bin";', "v0.63.0", "y.bin")
    with pytest.raises(bot.BotError, match="STEAMI_FIRMWARE_FILE"):
        bot.update_init_js('const STEAMI_FIRMWARE_VERSION = "v0.62.2";', "v0.63.0", "y.bin")


def test_replace_firmware_files_cleans_old_hex_and_bin(tmp_path):
    fw_dir = tmp_path / bot.FIRMWARE_DIR_REL
    fw_dir.mkdir(parents=True)
    (fw_dir / "steami-micropython-firmware-v0.62.2.hex").write_bytes(b"old-hex")
    (fw_dir / "firmware-micropython_v1.27.0-preview.hex").write_bytes(b"legacy")
    (fw_dir / "README.txt").write_text("keep me", encoding="utf-8")

    target, removed = bot.replace_firmware_files(tmp_path, "v0.63.0", b"new-bin")
    assert target == fw_dir / "steami-micropython-firmware-v0.63.0.bin"
    assert target.read_bytes() == b"new-bin"
    assert set(removed) == {
        "steami-micropython-firmware-v0.62.2.hex",
        "firmware-micropython_v1.27.0-preview.hex",
    }
    assert (fw_dir / "README.txt").exists()


def test_sync_opens_pr_and_closes_superseded_bot_pr(tmp_path):
    old_bot_pr = {
        "number": 42,
        "state": "OPEN",
        "mergedAt": None,
        "headRefName": "chore/steami-firmware-v0-62-3",
        "headRepositoryOwner": {"login": "steamicc"},
        "url": "https://github.com/vittascience/interfaces/pull/42",
    }
    human_edited_pr = {
        "number": 41,
        "state": "OPEN",
        "mergedAt": None,
        "headRefName": "chore/steami-firmware-v0-62-1",
        "headRepositoryOwner": {"login": "steamicc"},
        "url": "https://github.com/vittascience/interfaces/pull/41",
    }
    payload = b"STEAMI-BIN-CONTENT"
    runner = FakeRunner(
        release_tag="v0.63.0",
        existing_prs=[old_bot_pr, human_edited_pr],
        pr_commit_emails={42: ["bot@steami.cc"], 41: ["bot@steami.cc", "human@example.org"]},
        firmware_payload=payload,
    )

    result = bot.sync_vittascience_firmware(runner=runner, env=_base_env(), workdir=tmp_path)
    assert result["action"] == "opened"
    assert result["tag"] == "v0.63.0"
    assert result["closed"] == [42]
    assert runner.closed_prs == [42]

    assert runner.created_pr is not None
    assert runner.created_pr["repo"] == "vittascience/interfaces"
    assert runner.created_pr["base"] == "master"
    assert runner.created_pr["head"] == "steamicc:chore/steami-firmware-v0-63-0"
    assert runner.created_pr["title"] == "chore(steami): update MicroPython firmware to v0.63.0"
    assert hashlib.sha256(payload).hexdigest() in runner.created_pr["body"]
    assert (
        "https://github.com/steamicc/micropython-steami-lib/releases/tag/v0.63.0"
        in runner.created_pr["body"]
    )

    # Verify updated tree on disk
    repo_dir = tmp_path / "interfaces"
    assert (
        repo_dir / bot.FIRMWARE_DIR_REL / "steami-micropython-firmware-v0.63.0.bin"
    ).read_bytes() == payload
    assert not (
        repo_dir / bot.FIRMWARE_DIR_REL / "steami-micropython-firmware-v0.62.2.bin"
    ).exists()
    init_text = (repo_dir / bot.INIT_JS_REL).read_text(encoding="utf-8")
    assert 'const STEAMI_FIRMWARE_VERSION = "v0.63.0";' in init_text

    # Verify least-privilege token isolation across every subprocess call
    for args, _cwd, call_env in runner.calls:
        assert "FORK_TOKEN" not in call_env
        assert "UPSTREAM_PR_TOKEN" not in call_env
        is_fork_cmd = (
            (args[:2] == ["gh", "api"] and "/releases/" in args[2])
            or args[:3] == ["gh", "release", "download"]
            or (args[0] == "git" and ("push" in args or "ls-remote" in args))
        )
        is_upstream_cmd = args[:2] == ["gh", "pr"] or (
            args[:2] == ["gh", "api"] and "/commits" in args[2]
        )
        if is_fork_cmd:
            assert call_env.get("GH_TOKEN") == "app-fork-token"
        elif is_upstream_cmd:
            assert call_env.get("GH_TOKEN") == "pat-upstream-token"
        else:
            assert "GH_TOKEN" not in call_env


def test_sync_skips_when_already_up_to_date(tmp_path):
    runner = FakeRunner(release_tag="v0.62.2")
    result = bot.sync_vittascience_firmware(runner=runner, env=_base_env(), workdir=tmp_path)
    assert result == {"action": "up-to-date", "tag": "v0.62.2", "current_version": "v0.62.2"}
    assert runner.created_pr is None


def test_sync_skips_when_steami_not_integrated_upstream(tmp_path):
    init_js = SAMPLE_INIT_JS.replace('const STEAMI_FIRMWARE_VERSION = "v0.62.2";\n', "").replace(
        'const STEAMI_FIRMWARE_FILE = "steami-micropython-firmware-v0.62.2.bin";\n', ""
    )
    runner = FakeRunner(release_tag="v0.63.0", init_js=init_js)
    result = bot.sync_vittascience_firmware(runner=runner, env=_base_env(), workdir=tmp_path)
    assert result == {"action": "not-integrated", "tag": "v0.63.0"}
    assert runner.created_pr is None
    assert not any(
        call[0][0] == "git" and ("checkout" in call[0] or "push" in call[0])
        for call in runner.calls
    )


def test_sync_fails_when_only_file_constant_is_missing(tmp_path):
    init_js = SAMPLE_INIT_JS.replace(
        'const STEAMI_FIRMWARE_FILE = "steami-micropython-firmware-v0.62.2.bin";\n', ""
    )
    runner = FakeRunner(release_tag="v0.63.0", init_js=init_js)
    with pytest.raises(bot.BotError, match="STEAMI_FIRMWARE_FILE"):
        bot.sync_vittascience_firmware(runner=runner, env=_base_env(), workdir=tmp_path)
    assert runner.created_pr is None


def test_sync_skips_when_pr_already_open(tmp_path):
    runner = FakeRunner(
        release_tag="v0.63.0",
        existing_prs=[
            {
                "number": 55,
                "state": "OPEN",
                "mergedAt": None,
                "headRefName": "chore/steami-firmware-v0-63-0",
                "headRepositoryOwner": {"login": "steamicc"},
                "url": "https://github.com/vittascience/interfaces/pull/55",
            }
        ],
    )
    result = bot.sync_vittascience_firmware(runner=runner, env=_base_env(), workdir=tmp_path)
    assert result == {"action": "already-open", "tag": "v0.63.0", "pr": 55}


def test_sync_respects_human_refusal_of_closed_pr(tmp_path):
    runner = FakeRunner(
        release_tag="v0.63.0",
        existing_prs=[
            {
                "number": 56,
                "state": "CLOSED",
                "mergedAt": None,
                "headRefName": "chore/steami-firmware-v0-63-0",
                "headRepositoryOwner": {"login": "steamicc"},
                "url": "https://github.com/vittascience/interfaces/pull/56",
            }
        ],
    )
    result = bot.sync_vittascience_firmware(runner=runner, env=_base_env(), workdir=tmp_path)
    assert result == {"action": "refused", "tag": "v0.63.0", "pr": 56}


def test_sync_dry_run_does_not_push_or_open_pr(tmp_path):
    runner = FakeRunner(release_tag="v0.63.0")
    result = bot.sync_vittascience_firmware(
        runner=runner, env=_base_env(DRY_RUN="true"), workdir=tmp_path
    )
    assert result == {
        "action": "dry-run",
        "tag": "v0.63.0",
        "branch": "chore/steami-firmware-v0-63-0",
    }
    assert runner.created_pr is None
    assert not any(call[0][0] == "git" and "push" in call[0] for call in runner.calls)


def test_workflow_yaml_is_valid_and_guarded():
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    # PyYAML parses unquoted "on" as True
    triggers = wf.get("on", wf.get(True))
    assert "workflow_dispatch" in triggers
    assert "schedule" in triggers
    job = wf["jobs"]["update-vittascience"]
    assert job["if"] == "github.repository == 'steamicc/micropython-steami-lib'"
    steps = job["steps"]
    app_step = next(step for step in steps if step.get("id") == "app")
    assert app_step["with"]["owner"] == "steamicc"
    assert app_step["with"]["repositories"] == "micropython-steami-lib,interfaces"
    assert app_step["with"]["permission-contents"] == "write"
    sync_step = next(
        step
        for step in steps
        if "scripts/update_vittascience_firmware.py" in str(step.get("run", ""))
    )
    assert "FORK_TOKEN" in sync_step["env"]
    assert sync_step["env"]["UPSTREAM_PR_TOKEN"] == "${{ secrets.UPSTREAM_PR_TOKEN }}"
    assert "GH_TOKEN" not in sync_step["env"]
    # Every action must be pinned by full 40-char SHA
    for step in steps:
        uses = step.get("uses")
        if uses:
            _, sha = uses.split("@", 1)
            assert len(sha) == 40
