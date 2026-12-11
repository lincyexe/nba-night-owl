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


def relecteur_run(call_id, is_error=False):
    """A relecteur call and its result, as Claude Code writes them."""
    call = tool_use("Agent", {"subagent_type": "relecteur", "prompt": "relis"})
    call["message"]["content"][0]["id"] = call_id
    result = {"type": "tool_result", "tool_use_id": call_id, "content": "rapport"}
    if is_error:
        result["is_error"] = True
    return [call, {"type": "user", "message": {"content": [result]}}]


def bash_call(call_id, command):
    entry = tool_use("Bash", {"command": command})
    entry["message"]["content"][0]["id"] = call_id
    return entry


@pytest.mark.parametrize("command", ["gh pr merge 2 --merge", "gh -R x/y pr merge 1"])
def test_merge_allowed_after_relecteur_ran(command, tmp_path):
    transcript = write_transcript(tmp_path, relecteur_run("toolu_1"))
    assert run_merge(command, transcript).returncode == 0


def test_merge_blocked_when_relecteur_call_has_no_result(tmp_path):
    transcript = write_transcript(tmp_path, relecteur_run("toolu_1")[:1])
    assert_blocked(run_merge("gh pr merge 2 --merge", transcript))


def test_merge_blocked_when_fake_call_nested_in_other_tool(tmp_path):
    fake = relecteur_run("toolu_1")[0]["message"]["content"][0]
    entry = tool_use("mcp__x__tool", {"payload": fake})
    result = {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}]}}
    transcript = write_transcript(tmp_path, [entry, result])
    assert_blocked(run_merge("gh pr merge 2 --merge", transcript))


@pytest.mark.parametrize(
    "later_command",
    [
        'git commit -m "fix: x"',
        "git -C . commit --amend --no-edit",
        "git cherry-pick abc123",
        "git revert HEAD",
        "git merge feature/y",
        "git rebase main",
        "git pull",
        "git am patch.mbox",
    ],
)
def test_merge_blocked_when_code_committed_after_review(later_command, tmp_path):
    entries = relecteur_run("toolu_1") + [bash_call("toolu_2", later_command)]
    transcript = write_transcript(tmp_path, entries)
    assert_blocked(run_merge("gh pr merge 2 --merge", transcript))


def test_merge_command_itself_does_not_invalidate_review(tmp_path):
    # Seen live on 11/12: Claude Code writes the call to the transcript before
    # running the hook, and the merge command contained a `git pull`.
    command = "gh pr merge 2 --merge && git switch main && git pull --ff-only"
    entries = relecteur_run("toolu_1") + [bash_call("toolu_2", command)]
    transcript = write_transcript(tmp_path, entries)
    assert run_merge(command, transcript).returncode == 0


def test_commit_before_merge_in_same_command_is_blocked(tmp_path):
    # Bypass found by the relecteur on 11/12 in the previous fix.
    command = 'git commit -am "x" && git push && gh pr merge 2 --merge'
    entries = relecteur_run("toolu_1") + [bash_call("toolu_2", command)]
    transcript = write_transcript(tmp_path, entries)
    assert_blocked(run_merge(command, transcript))


def test_only_the_last_identical_call_is_excluded(tmp_path):
    command = "gh pr merge 2 --merge && git pull"
    entries = relecteur_run("toolu_1") + [bash_call("toolu_2", command), bash_call("toolu_3", command)]
    transcript = write_transcript(tmp_path, entries)
    assert_blocked(run_merge(command, transcript))


def test_merge_allowed_when_review_follows_last_commit(tmp_path):
    entries = [bash_call("toolu_0", 'git commit -m "fix: x"')] + relecteur_run("toolu_1")
    transcript = write_transcript(tmp_path, entries)
    assert run_merge("gh pr merge 2 --merge", transcript).returncode == 0


def test_merge_blocked_on_corrupt_transcript(tmp_path):
    path = tmp_path / "transcript.jsonl"
    path.write_bytes(b"\xff\xfe not utf-8\n")
    assert_blocked(run_merge("gh pr merge 2 --merge", str(path)))


def test_merge_blocked_when_transcript_path_not_a_string():
    assert_blocked(run_merge("gh pr merge 2 --merge", 123))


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
    entries = relecteur_run("toolu_1", is_error=True) + relecteur_run("toolu_2")
    transcript = write_transcript(tmp_path, entries)
    assert run_merge("gh pr merge 2 --merge", transcript).returncode == 0


def test_merge_blocked_when_transcript_missing(tmp_path):
    assert_blocked(run_merge("gh pr merge 2 --merge", str(tmp_path / "absent.jsonl")))


def test_invalid_json_does_not_block():
    result = subprocess.run(
        [sys.executable, str(HOOK)], input="not json", capture_output=True, text=True
    )
    assert result.returncode == 0
