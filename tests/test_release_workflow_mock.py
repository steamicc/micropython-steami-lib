"""Tests of the downstream bots that release.yml dispatches after a release.

The publish-release job asks the GitHub App for a token scoped to the
downstream repositories (step jeton_aval), then dispatches one bot per
"<repository> <workflow>" target. A target whose repository is missing from
the token cannot be dispatched, so both lists must stay in step.
"""

import re
from pathlib import Path

import yaml

RELEASE = Path(__file__).parent.parent / ".github" / "workflows" / "release.yml"

TARGETS = [
    "wiki_steami epinglages.yml",
    "micropython-steami epinglages.yml",
    "interfaces epinglages.yml",
    "micropython-steami-lib update-vittascience-firmware.yml",
]


def _steps():
    workflow = yaml.safe_load(RELEASE.read_text(encoding="utf-8"))
    return workflow["jobs"]["publish-release"]["steps"]


def _token_step():
    return next(step for step in _steps() if step.get("id") == "jeton_aval")


def _dispatch_step():
    return next(step for step in _steps() if "jeton_aval.outputs.token" in str(step.get("env")))


def _targets():
    # The targets may span several lines, joined by backslashes.
    loop = re.search(r"for cible in ((?:\"[^\"]*\"[\s\\]*)+);", _dispatch_step()["run"])
    assert loop, "no 'for cible in ...;' loop in the dispatch step"
    return re.findall(r"\"([^\"]*)\"", loop.group(1))


def test_token_covers_the_downstream_repositories():
    repositories = [repo.strip() for repo in _token_step()["with"]["repositories"].split(",")]
    assert repositories == [
        "wiki_steami",
        "micropython-steami",
        "interfaces",
        "micropython-steami-lib",
    ]


def test_token_can_dispatch_workflows():
    token = _token_step()
    assert token["with"]["permission-actions"] == "write"
    assert token["with"]["owner"] == "steamicc"
    assert token["continue-on-error"] is True


def test_release_dispatches_the_wiki_and_fork_bots():
    assert _targets() == TARGETS


def test_every_target_repository_is_in_the_token():
    repositories = {repo.strip() for repo in _token_step()["with"]["repositories"].split(",")}
    assert {target.split()[0] for target in _targets()} <= repositories


def test_a_failed_dispatch_does_not_fail_the_release():
    step = _dispatch_step()
    assert step["continue-on-error"] is True
    assert '|| echo "::warning::' in step["run"]
