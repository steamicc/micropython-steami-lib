#!/usr/bin/env python3
"""Open a pull request in vittascience/interfaces for the latest STeaMi firmware.

Run by .github/workflows/update-vittascience-firmware.yml after a release of
steamicc/micropython-steami-lib (or via workflow_dispatch / daily catch-up).

Workflow:
1. Resolve the target release tag of steamicc/micropython-steami-lib (from
   RELEASE_TAG or the latest published non-draft release) and locate its
   `steami-micropython-firmware-<tag>.bin` asset.
2. Read `openInterface/steami/assets/js/constants/main/init.js` on the upstream
   base branch (`vittascience/interfaces`, `master`): only advance strictly
   forward (never downgrade or no-op). If `STEAMI_FIRMWARE_VERSION` is absent
   (STeaMi not integrated upstream yet), stop successfully without pushing.
3. Inspect existing pull requests on `UPSTREAM_REPO` opened from
   `<fork_owner>:chore/steami-firmware-v*`:
   - If a PR for this tag is already open, leave it untouched.
   - If a PR for this tag was closed without merging, treat it as a human
     refusal and stop.
4. Download the `.bin` asset, clone `UPSTREAM_REPO` shallowly, replace any
   previous STeaMi firmware file in `openInterface/steami/assets/firmware/`
   with `steami-micropython-firmware-<tag>.bin`, and update
   `STEAMI_FIRMWARE_VERSION` and `STEAMI_FIRMWARE_FILE` in `init.js`.
5. Commit on `chore/steami-firmware-vX-Y-Z` under ROBOT_GIT_NAME /
   ROBOT_GIT_EMAIL, push to `FORK_REPO` (`steamicc/interfaces`) using the
   `steamicc` GitHub App token (`FORK_TOKEN`) via an environment-based
   credential helper, open a cross-repo PR on `UPSTREAM_REPO` using
   `UPSTREAM_PR_TOKEN`, and close superseded older bot PRs (only when all
   their commits were made by the bot).

Python 3.10+, standard library only. External commands (`gh`, `git`) run
through a Runner object that unit tests replace.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

LIB_REPO = "steamicc/micropython-steami-lib"
DEFAULT_UPSTREAM_REPO = "vittascience/interfaces"
DEFAULT_FORK_REPO = "steamicc/interfaces"
DEFAULT_BASE_BRANCH = "master"

FIRMWARE_DIR_REL = Path("openInterface/steami/assets/firmware")
INIT_JS_REL = Path("openInterface/steami/assets/js/constants/main/init.js")
BRANCH_PREFIX = "chore/steami-firmware-v"

TAG_RE = re.compile(r"^v([0-9]+)\.([0-9]+)\.([0-9]+)$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
BOT_BRANCH_RE = re.compile("^" + re.escape(BRANCH_PREFIX) + r"([0-9]+)-([0-9]+)-([0-9]+)$")

VERSION_CONST_RE = re.compile(r'(const\s+STEAMI_FIRMWARE_VERSION\s*=\s*)(["\'])([^"\']+)\2(;)')
FILE_CONST_RE = re.compile(r'(const\s+STEAMI_FIRMWARE_FILE\s*=\s*)(["\'])([^"\']+)\2(;)')
OLD_FIRMWARE_PATTERNS = (
    "steami-micropython-firmware-*.bin",
    "steami-micropython-firmware-*.hex",
    "firmware-micropython_*.hex",
    "firmware-micropython_*.bin",
)

# Credentials read from the environment so tokens never appear in argv or .git/config.
CREDENTIAL_HELPER = (
    'credential.helper=!f() { echo "username=x-access-token"; echo "password=$GH_TOKEN"; }; f'
)
TOKEN_ENV_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "FORK_TOKEN", "UPSTREAM_PR_TOKEN")


def scoped_env(base_env, token=None):
    """Return a copy of `base_env` stripped of all token vars, with optional `GH_TOKEN`."""
    clean = {k: v for k, v in base_env.items() if k not in TOKEN_ENV_KEYS}
    if token:
        clean["GH_TOKEN"] = token
    return clean


class BotError(Exception):
    """Unrecoverable error that fails the workflow run."""


class Result:
    """Subprocess-like result returned by Runner.run."""

    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class Runner:
    """Runs real git/gh commands; replaced by a fake in unit tests."""

    def run(self, args, cwd=None, env=None):
        sys.stdout.flush()
        proc = subprocess.run(
            args,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return Result(proc.returncode, proc.stdout or "", proc.stderr or "")


def log(message):
    print(message, flush=True)


def parse_version(tag):
    """Parse 'vX.Y.Z' into (X, Y, Z) ints, or raise BotError."""
    match = TAG_RE.match(tag or "")
    if not match:
        raise BotError(f"Invalid release tag: {tag!r} (expected vX.Y.Z)")
    return tuple(int(part) for part in match.groups())


def branch_for_tag(tag):
    """Return the bot branch name for a release tag ('chore/steami-firmware-vX-Y-Z')."""
    major, minor, patch = parse_version(tag)
    return f"{BRANCH_PREFIX}{major}-{minor}-{patch}"


def tag_from_branch(branch):
    """Extract 'vX.Y.Z' from a bot branch name, or return None."""
    match = BOT_BRANCH_RE.match(branch or "")
    if not match:
        return None
    return f"v{match.group(1)}.{match.group(2)}.{match.group(3)}"


def firmware_filename(tag):
    """Return the expected .bin asset filename for `tag`."""
    parse_version(tag)
    return f"steami-micropython-firmware-{tag}.bin"


def validate_repo(repo, label):
    if not REPO_RE.match(repo or ""):
        raise BotError(f"Invalid {label} repository: {repo!r}")
    return repo


def validate_branch(branch):
    if not BRANCH_NAME_RE.match(branch or ""):
        raise BotError(f"Invalid base branch: {branch!r}")
    return branch


def extract_pinned_version(init_js_text):
    """Read STEAMI_FIRMWARE_VERSION from init.js, or return None if absent."""
    match = VERSION_CONST_RE.search(init_js_text)
    if not match:
        return None
    return match.group(3)


def update_init_js(init_js_text, tag, filename):
    """Update STEAMI_FIRMWARE_VERSION and STEAMI_FIRMWARE_FILE in init.js."""
    parse_version(tag)
    if not VERSION_CONST_RE.search(init_js_text):
        raise BotError("STEAMI_FIRMWARE_VERSION constant not found in init.js")
    if not FILE_CONST_RE.search(init_js_text):
        raise BotError("STEAMI_FIRMWARE_FILE constant not found in init.js")

    updated = VERSION_CONST_RE.sub(rf"\g<1>\g<2>{tag}\g<2>\g<4>", init_js_text, count=1)
    updated = FILE_CONST_RE.sub(rf"\g<1>\g<2>{filename}\g<2>\g<4>", updated, count=1)
    return updated


def replace_firmware_files(repo_root, tag, firmware_bytes):
    """Remove previous STeaMi firmware files and write the new .bin file."""
    fw_dir = Path(repo_root) / FIRMWARE_DIR_REL
    fw_dir.mkdir(parents=True, exist_ok=True)
    target_name = firmware_filename(tag)
    removed = []
    for pattern in OLD_FIRMWARE_PATTERNS:
        for existing in sorted(fw_dir.glob(pattern)):
            if existing.name != target_name and existing.is_file():
                existing.unlink()
                removed.append(existing.name)
    target_path = fw_dir / target_name
    target_path.write_bytes(firmware_bytes)
    return target_path, removed


def run_checked(runner, args, cwd=None, env=None, context="command"):
    res = runner.run(args, cwd=cwd, env=env)
    if res.returncode != 0:
        detail = (res.stderr or res.stdout).strip()
        raise BotError(f"{context} failed (exit {res.returncode}): {detail}")
    return res


def resolve_release(runner, requested_tag, env):
    """Return (tag, asset_name) for the requested or latest published release."""
    if requested_tag:
        parse_version(requested_tag)
        endpoint = f"repos/{LIB_REPO}/releases/tags/{requested_tag}"
    else:
        endpoint = f"repos/{LIB_REPO}/releases/latest"
    res = run_checked(
        runner,
        ["gh", "api", endpoint],
        env=env,
        context=f"Fetch release metadata ({endpoint})",
    )
    release = json.loads(res.stdout)
    if release.get("draft"):
        raise BotError(f"Release {release.get('tag_name')!r} is still a draft")
    tag = release.get("tag_name") or ""
    parse_version(tag)
    expected_asset = firmware_filename(tag)
    assets = [a.get("name") for a in release.get("assets", [])]
    if expected_asset not in assets:
        raise BotError(
            f"Release {tag} of {LIB_REPO} does not contain asset {expected_asset!r} "
            f"(available: {', '.join(str(a) for a in assets) or 'none'})"
        )
    return tag, expected_asset


def list_bot_prs(runner, upstream_repo, fork_owner, env):
    """List open and closed PRs on upstream opened from fork_owner's bot branches."""
    res = run_checked(
        runner,
        [
            "gh",
            "pr",
            "list",
            "--repo",
            upstream_repo,
            "--state",
            "all",
            "--limit",
            "50",
            "--json",
            "number,state,mergedAt,headRefName,headRepositoryOwner,url",
        ],
        env=env,
        context=f"List pull requests on {upstream_repo}",
    )
    prs = json.loads(res.stdout or "[]")
    result = []
    for pr in prs:
        owner = (pr.get("headRepositoryOwner") or {}).get("login", "")
        branch = pr.get("headRefName") or ""
        if owner.lower() == fork_owner.lower() and tag_from_branch(branch) is not None:
            result.append(pr)
    return result


def pr_has_only_bot_commits(runner, upstream_repo, pr_number, bot_email, env):
    """Return True if every commit on `pr_number` was authored by the bot."""
    res = run_checked(
        runner,
        [
            "gh",
            "api",
            f"repos/{upstream_repo}/pulls/{pr_number}/commits",
            "--jq",
            "[.[].commit.author.email]",
        ],
        env=env,
        context=f"Inspect commits on PR #{pr_number}",
    )
    emails = json.loads(res.stdout or "[]")
    if not emails:
        return False
    return all((email or "").lower() == bot_email.lower() for email in emails)


def build_pr_body(tag, asset_name, size_bytes, sha256_hex, previous_version):
    release_url = f"https://github.com/{LIB_REPO}/releases/tag/{tag}"
    from_line = (
        f"Updates the bundled STeaMi MicroPython firmware from `{previous_version}` to `{tag}`."
        if previous_version
        else f"Updates the bundled STeaMi MicroPython firmware to `{tag}`."
    )
    return (
        f"{from_line}\n\n"
        f"- **Release**: [{LIB_REPO} {tag}]({release_url})\n"
        f"- **File**: `openInterface/steami/assets/firmware/{asset_name}` ({size_bytes} bytes)\n"
        f"- **SHA-256**: `{sha256_hex}`\n\n"
        f"Updated automatically from [{LIB_REPO}](https://github.com/{LIB_REPO}).\n"
    )


def close_superseded_prs(runner, upstream_repo, bot_prs, new_tag, new_pr_url, bot_email, env):
    """Close older open bot PRs that have no human commits."""
    new_ver = parse_version(new_tag)
    closed = []
    for pr in bot_prs:
        if pr.get("state") != "OPEN":
            continue
        pr_tag = tag_from_branch(pr.get("headRefName", ""))
        if not pr_tag or parse_version(pr_tag) >= new_ver:
            continue
        number = pr["number"]
        if not pr_has_only_bot_commits(runner, upstream_repo, number, bot_email, env):
            log(f"Keeping older PR #{number} ({pr_tag}) open: contains non-bot commits.")
            continue
        comment = f"Superseded by {new_pr_url} ({new_tag})."
        run_checked(
            runner,
            ["gh", "pr", "close", str(number), "--repo", upstream_repo, "--comment", comment],
            env=env,
            context=f"Close superseded PR #{number}",
        )
        closed.append(number)
    return closed


def prepare_and_push_commit(
    runner, repo_dir, tag, asset_name, firmware_bytes, fork_repo, env, fork_env
):
    """Update files in `repo_dir`, commit on the bot branch, and push to `fork_repo`."""
    init_path = Path(repo_dir) / INIT_JS_REL
    if not init_path.is_file():
        raise BotError(f"Expected file not found in upstream repository: {INIT_JS_REL}")
    original_init = init_path.read_text(encoding="utf-8")
    current_version = extract_pinned_version(original_init)
    if current_version is None:
        return {"status": "not-integrated"}
    if (
        current_version
        and TAG_RE.match(current_version)
        and parse_version(tag) <= parse_version(current_version)
    ):
        return {"status": "up-to-date", "current_version": current_version}

    local_env = scoped_env(env)
    branch = branch_for_tag(tag)
    run_checked(
        runner,
        ["git", "checkout", "-b", branch],
        cwd=repo_dir,
        env=local_env,
        context="git checkout",
    )

    replace_firmware_files(repo_dir, tag, firmware_bytes)
    init_path.write_text(update_init_js(original_init, tag, asset_name), encoding="utf-8")

    run_checked(
        runner,
        ["git", "add", "--all", str(FIRMWARE_DIR_REL), str(INIT_JS_REL)],
        cwd=repo_dir,
        env=local_env,
        context="git add",
    )

    commit_msg = f"chore(steami): update MicroPython firmware to {tag}"
    bot_name = env["ROBOT_GIT_NAME"]
    bot_email = env["ROBOT_GIT_EMAIL"]
    run_checked(
        runner,
        [
            "git",
            "-c",
            f"user.name={bot_name}",
            "-c",
            f"user.email={bot_email}",
            "commit",
            "-m",
            commit_msg,
        ],
        cwd=repo_dir,
        env=local_env,
        context="git commit",
    )

    if env.get("DRY_RUN", "").lower() == "true":
        return {
            "status": "dry-run",
            "branch": branch,
            "current_version": current_version,
            "commit_msg": commit_msg,
        }

    fork_url = f"https://github.com/{fork_repo}.git"
    ls_res = run_checked(
        runner,
        ["git", "-c", CREDENTIAL_HELPER, "ls-remote", "--heads", fork_url, f"refs/heads/{branch}"],
        cwd=repo_dir,
        env=fork_env,
        context=f"Check remote branch {branch} on {fork_repo}",
    )
    existing_sha = ls_res.stdout.strip().split()[0] if ls_res.stdout.strip() else ""
    lease_arg = f"--force-with-lease=refs/heads/{branch}:{existing_sha}"
    run_checked(
        runner,
        ["git", "-c", CREDENTIAL_HELPER, "push", lease_arg, fork_url, f"HEAD:refs/heads/{branch}"],
        cwd=repo_dir,
        env=fork_env,
        context=f"git push to {fork_repo}",
    )
    return {
        "status": "pushed",
        "branch": branch,
        "current_version": current_version,
        "commit_msg": commit_msg,
    }


def sync_vittascience_firmware(runner=None, env=None, workdir=None):
    """Main bot entry point. Returns a dict describing the action taken."""
    runner = runner or Runner()
    env = dict(os.environ if env is None else env)

    upstream_repo = validate_repo(env.get("UPSTREAM_REPO", DEFAULT_UPSTREAM_REPO), "upstream")
    fork_repo = validate_repo(env.get("FORK_REPO", DEFAULT_FORK_REPO), "fork")
    base_branch = validate_branch(env.get("BASE_BRANCH", DEFAULT_BASE_BRANCH))
    bot_name = env.get("ROBOT_GIT_NAME", "").strip()
    bot_email = env.get("ROBOT_GIT_EMAIL", "").strip()
    if not bot_name or not bot_email:
        raise BotError("ROBOT_GIT_NAME and ROBOT_GIT_EMAIL must be set")

    fork_token = env.get("FORK_TOKEN") or env.get("GH_TOKEN")
    upstream_token = env.get("UPSTREAM_PR_TOKEN") or env.get("GH_TOKEN")
    if not fork_token:
        raise BotError("FORK_TOKEN (or GH_TOKEN) must be set")
    if not upstream_token:
        raise BotError("UPSTREAM_PR_TOKEN (or GH_TOKEN) must be set")

    fork_env = scoped_env(env, fork_token)
    upstream_env = scoped_env(env, upstream_token)
    local_env = scoped_env(env)

    fork_owner = fork_repo.split("/", 1)[0]
    requested_tag = env.get("RELEASE_TAG", "").strip()
    tag, asset_name = resolve_release(runner, requested_tag, fork_env)
    log(f"Target release: {LIB_REPO} {tag} ({asset_name})")

    bot_prs = list_bot_prs(runner, upstream_repo, fork_owner, upstream_env)
    target_branch = branch_for_tag(tag)
    for pr in bot_prs:
        if pr.get("headRefName") != target_branch:
            continue
        if pr.get("state") == "OPEN":
            log(f"PR #{pr['number']} for {tag} is already open ({pr.get('url', '')}).")
            return {"action": "already-open", "tag": tag, "pr": pr["number"]}
        if not pr.get("mergedAt"):
            log(
                f"PR #{pr['number']} for {tag} was closed without merging (human refusal); skipping."
            )
            return {"action": "refused", "tag": tag, "pr": pr["number"]}

    with tempfile.TemporaryDirectory(prefix="vittascience-fw-") as tmp_str:
        base_dir = Path(workdir) if workdir is not None else Path(tmp_str)
        dl_dir = base_dir / "download"
        dl_dir.mkdir(parents=True, exist_ok=True)
        run_checked(
            runner,
            [
                "gh",
                "release",
                "download",
                tag,
                "--repo",
                LIB_REPO,
                "--pattern",
                asset_name,
                "--dir",
                str(dl_dir),
                "--clobber",
            ],
            env=fork_env,
            context=f"Download {asset_name} from {LIB_REPO} {tag}",
        )
        fw_path = dl_dir / asset_name
        if not fw_path.is_file():
            raise BotError(f"Downloaded firmware file not found: {fw_path}")
        firmware_bytes = fw_path.read_bytes()
        sha256_hex = hashlib.sha256(firmware_bytes).hexdigest()

        repo_dir = base_dir / "interfaces"
        upstream_url = f"https://github.com/{upstream_repo}.git"
        run_checked(
            runner,
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                base_branch,
                "--single-branch",
                upstream_url,
                str(repo_dir),
            ],
            env=local_env,
            context=f"Clone {upstream_repo} ({base_branch})",
        )

        outcome = prepare_and_push_commit(
            runner, repo_dir, tag, asset_name, firmware_bytes, fork_repo, env, fork_env
        )
        if outcome["status"] == "not-integrated":
            log(
                f"::notice::{upstream_repo} ({base_branch}) has no STEAMI_FIRMWARE_VERSION "
                f"in {INIT_JS_REL}: STeaMi is not integrated upstream yet; nothing to do."
            )
            return {"action": "not-integrated", "tag": tag}

        if outcome["status"] == "up-to-date":
            log(
                f"{upstream_repo} is already at {outcome['current_version']} "
                f"(target {tag}); nothing to do."
            )
            return {
                "action": "up-to-date",
                "tag": tag,
                "current_version": outcome["current_version"],
            }

        if outcome["status"] == "dry-run":
            log(
                f"Dry run complete: prepared commit on {outcome['branch']}; no push or PR created."
            )
            return {"action": "dry-run", "tag": tag, "branch": outcome["branch"]}

        pr_body = build_pr_body(
            tag, asset_name, len(firmware_bytes), sha256_hex, outcome["current_version"]
        )
        pr_res = run_checked(
            runner,
            [
                "gh",
                "pr",
                "create",
                "--repo",
                upstream_repo,
                "--base",
                base_branch,
                "--head",
                f"{fork_owner}:{outcome['branch']}",
                "--title",
                outcome["commit_msg"],
                "--body",
                pr_body,
            ],
            env=upstream_env,
            context=f"Open PR on {upstream_repo}",
        )
        pr_url = pr_res.stdout.strip()
        log(f"Opened pull request: {pr_url}")
        closed = close_superseded_prs(
            runner, upstream_repo, bot_prs, tag, pr_url, bot_email, upstream_env
        )
        return {"action": "opened", "tag": tag, "pr_url": pr_url, "closed": closed}


def main():
    try:
        sync_vittascience_firmware()
        return 0
    except BotError as err:
        print(f"::error::{err}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
