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


def write_transcript(tmp_path, entries):
    path = tmp_path / "transcript.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    return str(path)


def tool_use(name, tool_input):
    return {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]},
    }


def run_merge(command, transcript_path):
    payload = json.dumps(
        {"tool_input": {"command": command}, "transcript_path": transcript_path}
    )
    return subprocess.run(
        [sys.executable, str(HOOK)], input=payload, capture_output=True, text=True
    )


@pytest.mark.parametrize("command", ["gh pr merge 2 --merge", "gh -R x/y pr merge 1"])
def test_merge_allowed_after_relecteur_ran(command, tmp_path):
    transcript = write_transcript(
        tmp_path, [tool_use("Agent", {"subagent_type": "relecteur", "prompt": "relis"})]
    )
    assert run_merge(command, transcript).returncode == 0


def test_merge_blocked_when_relecteur_did_not_run(tmp_path):
    transcript = write_transcript(
        tmp_path, [tool_use("Agent", {"subagent_type": "general-purpose", "prompt": "x"})]
    )
    result = run_merge("gh pr merge 2 --merge", transcript)
    assert_blocked(result)
    assert "relecteur" in result.stderr


def test_merge_blocked_when_relecteur_only_mentioned_in_text(tmp_path):
    # Text or a Bash command quoting the agent name does not count as a review.
    transcript = write_transcript(
        tmp_path,
        [
            {"type": "user", "message": {"content": 'subagent_type "relecteur"'}},
            tool_use("Bash", {"command": 'echo \'{"subagent_type": "relecteur"}\''}),
        ],
    )
    assert_blocked(run_merge("gh pr merge 2 --merge", transcript))


def test_merge_blocked_when_relecteur_call_failed(tmp_path):
    # Seen live on 11/12: "Agent type 'relecteur' not found" before a session reload.
    call = tool_use("Agent", {"subagent_type": "relecteur", "prompt": "relis"})
    call["message"]["content"][0]["id"] = "toolu_1"
    error = {
        "type": "user",
        "message": {
            "content": [
                {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True,
                 "content": "Agent type 'relecteur' not found."}
            ]
        },
    }
    transcript = write_transcript(tmp_path, [call, error])
    assert_blocked(run_merge("gh pr merge 2 --merge", transcript))


def test_merge_allowed_when_one_relecteur_call_succeeded(tmp_path):
    failed = tool_use("Agent", {"subagent_type": "relecteur", "prompt": "relis"})
    failed["message"]["content"][0]["id"] = "toolu_1"
    error = {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True, "content": "x"}]}}
    ok = tool_use("Agent", {"subagent_type": "relecteur", "prompt": "relis"})
    ok["message"]["content"][0]["id"] = "toolu_2"
    transcript = write_transcript(tmp_path, [failed, error, ok])
    assert run_merge("gh pr merge 2 --merge", transcript).returncode == 0


def test_merge_blocked_when_transcript_missing(tmp_path):
    assert_blocked(run_merge("gh pr merge 2 --merge", str(tmp_path / "absent.jsonl")))


def test_invalid_json_does_not_block():
    result = subprocess.run(
        [sys.executable, str(HOOK)], input="not json", capture_output=True, text=True
    )
    assert result.returncode == 0
