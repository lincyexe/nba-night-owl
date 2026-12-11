"""Tests for the PreToolUse hook .claude/hooks/garde-git.py.

The hook reads a tool call as JSON on stdin and exits with 2 to block it,
0 to allow it.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "garde-git.py"


def run_hook(command, cwd=None):
    payload = json.dumps({"tool_input": {"command": command}})
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        cwd=cwd,
    )


def assert_blocked(result):
    assert result.returncode == 2, result.stderr
    # Exact refusal prefix: a missing script also exits with 2 and prints its path.
    assert result.stderr.startswith("Bloqué par le hook garde-git"), result.stderr


def make_repo(tmp_path, branch):
    subprocess.run(["git", "init", "-q", "-b", branch], cwd=tmp_path, check=True)
    return tmp_path


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git push origin HEAD:main",
        "git push -u origin main",
        "git push --force origin feature/x",
        "git push -f",
        "git push --force-with-lease origin feature/x",
        "cat .env",
        "source .env.local",
        "head -n 3 ./.env",
        "git status && git push origin main",
        "gh pr merge 1",
        "gh pr merge 2 --merge",
        # Bypasses found by the relecteur on 11/12.
        "ls\ngit push origin main",
        "(git push origin main)",
        "{ git push origin main; }",
        "if true; then git push origin main; fi",
        'bash -c "git push origin main"',
        "sh -c 'git push -f origin x'",
        'eval "git push origin main"',
        "sudo git push origin main",
        "env git push origin main",
        "/usr/bin/git push origin main",
        "git push --all origin",
        "git push --mirror origin",
        "gh -R x/y pr merge 1",
        "gh --repo x/y pr merge 1",
        "gh api repos/x/y/pulls/1/merge -X PUT",
        "python3 -c \"print(open('.env').read())\"",
        "git push origin :main",
        "git push --delete origin main",
    ],
)
def test_blocked_commands(command):
    assert_blocked(run_hook(command))


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git push -u origin feature/outils",
        'echo "git push origin main"',
        "python3 -m pytest",
        "git log --oneline",
        "gh pr create --title x --body y",
        "ls -a",
        "cat .env.example",
        "git add .env.example",
        "ls .envrc",
        'git commit -m "docs: push -f"',
        # False positive hit live on 11/12: a commit message mentioning the file.
        'git commit -m "fix: handle .env.local and .env in hook"',
        'git commit -q --message="fix: .env"',
        "git merge main",
    ],
)
def test_allowed_commands(command, tmp_path):
    repo = make_repo(tmp_path, "feature/x")
    result = run_hook(command, cwd=repo)
    assert result.returncode == 0, result.stderr


def test_bare_push_on_main_is_blocked(tmp_path):
    repo = make_repo(tmp_path, "main")
    assert_blocked(run_hook("git push", cwd=repo))


def test_bare_push_on_feature_branch_is_allowed(tmp_path):
    repo = make_repo(tmp_path, "feature/x")
    assert run_hook("git push", cwd=repo).returncode == 0


def test_commit_on_main_is_blocked(tmp_path):
    repo = make_repo(tmp_path, "main")
    assert_blocked(run_hook('git commit -m "feat: x"', cwd=repo))


@pytest.mark.parametrize("command", ["git push origin HEAD", "git push origin @"])
def test_push_head_on_main_is_blocked(command, tmp_path):
    repo = make_repo(tmp_path, "main")
    assert_blocked(run_hook(command, cwd=repo))


def test_push_head_on_feature_branch_is_allowed(tmp_path):
    repo = make_repo(tmp_path, "feature/x")
    assert run_hook("git push origin HEAD", cwd=repo).returncode == 0


def test_merge_on_main_is_blocked(tmp_path):
    repo = make_repo(tmp_path, "main")
    assert_blocked(run_hook("git merge feature/x", cwd=repo))


def test_commit_on_feature_branch_is_allowed(tmp_path):
    repo = make_repo(tmp_path, "feature/x")
    assert run_hook('git commit -m "feat: x"', cwd=repo).returncode == 0


def test_invalid_json_does_not_block():
    result = subprocess.run(
        [sys.executable, str(HOOK)], input="not json", capture_output=True, text=True
    )
    assert result.returncode == 0
