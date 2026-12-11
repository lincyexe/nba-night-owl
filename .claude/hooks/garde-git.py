"""PreToolUse hook on Bash: refuse the commands forbidden by CLAUDE.md.

Claude Code sends the tool call as JSON on stdin. Exit code 2 blocks the
command and the stderr message is sent back to the agent; exit code 0 lets
it run.

Blocked: push to main (explicitly, via HEAD, --all or --mirror), forced
push, commit or merge on main, any command touching a .env file (except
.env.example/.sample/.template). Review gate: merging a PR (`gh pr merge`,
`gh api .../merge`) is allowed only if the `relecteur` agent has run in the
session, read from the transcript Claude Code passes as `transcript_path`.

Scope: this hook catches mistakes, not a deliberate bypass. Shell variables
(`B=main; git push origin $B`), command substitution and globs (`cat .en*`)
are not resolved. Unreadable input is let through with a warning (fail open),
but an unreadable transcript blocks the merge (fail closed). Known limits of
the review gate: `gh api graphql` mutations are not inspected, and an agent
able to write the transcript file could forge a review.
"""

import json
import os
import re
import shlex
import subprocess
import sys

PREFIX = "Bloqué par le hook garde-git : "
OPERATORS = {"&&", "||", ";", "|", "&", ";;", "|&", "(", ")"}
LEADING_WORDS = {"{", "}", "!", "if", "then", "else", "elif", "do", "while", "until", "time"}
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "nice", "xargs"}
SHELLS = {"bash", "sh", "zsh", "dash"}
ENV_FILE = re.compile(r"(?<![\w.-])\.env(?:\.([\w-]+))?(?![\w-])")
ENV_ALLOWED_SUFFIXES = {"example", "sample", "template"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PROTECTED = {"main", "refs/heads/main"}
GH_OPTIONS_WITH_VALUE = {"-R", "--repo"}
# The command Claude Code asked to run (set in main), excluded from the review check.
TOP_LEVEL_COMMAND = {"value": None}
COMMIT_CREATING = {"commit", "cherry-pick", "revert", "merge", "rebase", "am", "pull"}


def tokenize(command):
    """Split a shell command into tokens, keeping quoted strings whole.

    Newlines separate commands like ";" does.
    """
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return command.split()


def segments(tokens):
    """Split tokens into simple commands on shell operators."""
    current = []
    for token in tokens:
        if token in OPERATORS:
            if current:
                yield current
            current = []
        else:
            current.append(token)
    if current:
        yield current


def current_branch(cwd=None):
    result = subprocess.run(
        ["git", "symbolic-ref", "--short", "HEAD"],
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def strip_prefix(tokens):
    """Drop shell keywords, assignments and wrappers before the real program."""
    while tokens:
        head = tokens[0]
        if head in LEADING_WORDS or ASSIGNMENT.match(head):
            tokens = tokens[1:]
        elif os.path.basename(head) in WRAPPERS:
            tokens = tokens[1:]
            while tokens and tokens[0].startswith("-"):
                tokens = tokens[1:]
        else:
            break
    return tokens


def git_subcommand(args):
    """Return (subcommand, its arguments, -C directory) for a git call."""
    cwd = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-C", "-c"):
            if arg == "-C" and i + 1 < len(args):
                cwd = args[i + 1]
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        return arg, args[i + 1 :], cwd
    return None, [], cwd


def is_force_flag(arg):
    if arg.startswith("--force"):
        return True
    return arg.startswith("-") and not arg.startswith("--") and "f" in arg[1:]


def check_push(args, cwd):
    if any(is_force_flag(a) for a in args):
        return "pas de push forcé."
    if "--all" in args or "--mirror" in args:
        return "pas de push --all ou --mirror, il pousserait main."
    positionals = [a for a in args if not a.startswith("-")]
    refspecs = positionals[1:]
    for refspec in refspecs:
        if refspec.startswith("+"):
            return "pas de push forcé."
        destination = refspec.split(":")[-1]
        if destination in ("HEAD", "@"):
            destination = current_branch(cwd)
        if destination in PROTECTED:
            return "pas de push vers main, passer par une branche et une PR."
    if not refspecs and current_branch(cwd) == "main":
        return "pas de push depuis main, passer par une branche et une PR."
    return None


def relecteur_ran(transcript_path, current_command=None):
    """True if a relecteur call succeeded after the last `git commit`.

    `current_command` is the command being checked: Claude Code already wrote
    it to the transcript, so it must not count as a commit made after review.

    Only the top-level content blocks of "assistant" (tool calls) and "user"
    (tool results) entries are read. A call counts once its result is in the
    transcript without `is_error`. Any unreadable transcript means no review
    (fail closed).
    """
    if not isinstance(transcript_path, str) or not transcript_path:
        return False
    try:
        return _review_after_last_commit(transcript_path, current_command)
    except Exception:
        return False


def _review_after_last_commit(transcript_path, current_command):
    pending = {}  # relecteur tool_use id -> position of the call
    reviews = []  # positions of relecteur calls that succeeded
    commits = []  # positions of Bash calls that create commits
    last_bash = None  # (position, command) of the last Bash call
    with open(transcript_path, encoding="utf-8") as transcript:
        for position, line in enumerate(transcript):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or entry.get("type") not in ("assistant", "user"):
                continue
            content = (entry.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
                if block.get("type") == "tool_use":
                    if (
                        block.get("name") in ("Agent", "Task")
                        and tool_input.get("subagent_type") == "relecteur"
                        and block.get("id")
                    ):
                        pending[block["id"]] = position
                    elif block.get("name") == "Bash":
                        command = tool_input.get("command")
                        last_bash = (position, command)
                        if _is_commit(command):
                            commits.append(position)
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in pending:
                    if not block.get("is_error"):
                        reviews.append(pending[block["tool_use_id"]])
    # The command being checked is the last Bash call: its own segments are
    # judged by _commit_before_merge, not as a past commit.
    if last_bash and last_bash[1] == current_command and commits and commits[-1] == last_bash[0]:
        commits.pop()
    last_commit = commits[-1] if commits else -1
    return any(review > last_commit for review in reviews)


def _segment_is_commit(tokens):
    tokens = strip_prefix(tokens)
    return bool(tokens) and os.path.basename(tokens[0]) == "git" and (
        git_subcommand(tokens[1:])[0] in COMMIT_CREATING
    )


def _is_commit(command):
    if not isinstance(command, str):
        return False
    return any(_segment_is_commit(tokens) for tokens in segments(tokenize(command)))


def _gh_positionals(args):
    positionals = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in GH_OPTIONS_WITH_VALUE:
            i += 2
            continue
        if not arg.startswith("-"):
            positionals.append(arg)
        i += 1
    return positionals


def _is_merge(positionals):
    return positionals[:2] == ["pr", "merge"] or (
        positionals[:1] == ["api"] and any(re.search(r"/merge\b", a) for a in positionals)
    )


def _commit_before_merge(command):
    """True if the command creates a commit before it merges (unreviewed code)."""
    if not isinstance(command, str):
        return False
    for tokens in segments(tokenize(command)):
        stripped = strip_prefix(tokens)
        if stripped and os.path.basename(stripped[0]) == "gh" and _is_merge(_gh_positionals(stripped[1:])):
            return False
        if _segment_is_commit(tokens):
            return True
    return False


def check_merge(transcript_path, current_command):
    if _commit_before_merge(current_command):
        return "pas de commit dans la même commande avant une fusion : relire d'abord."
    if relecteur_ran(transcript_path, current_command):
        return None
    return "pas de fusion sans relecture : lancer d'abord l'agent relecteur."


def check_gh(args, transcript_path):
    if _is_merge(_gh_positionals(args)):
        return check_merge(transcript_path, TOP_LEVEL_COMMAND["value"])
    return None


def without_commit_messages(tokens):
    """Drop `git commit` message values: text about a file is not access to it."""
    kept = []
    skip_next = False
    for token in tokens:
        if skip_next:
            skip_next = False
        elif token in ("-m", "--message"):
            skip_next = True
        elif token.startswith("--message=") or (token.startswith("-m") and len(token) > 2):
            continue
        else:
            kept.append(token)
    return kept


def touches_env_file(tokens):
    for token in tokens:
        for match in ENV_FILE.finditer(token):
            if match.group(1) not in ENV_ALLOWED_SUFFIXES:
                return True
    return False


def check_segment(tokens, transcript_path=None):
    tokens = strip_prefix(tokens)
    if not tokens:
        return None

    program, args = os.path.basename(tokens[0]), tokens[1:]
    checked = tokens
    if program == "git" and git_subcommand(args)[0] == "commit":
        checked = without_commit_messages(tokens)
    if touches_env_file(checked):
        return "pas de lecture ni de manipulation de fichier .env."

    if program in SHELLS and "-c" in args:
        index = args.index("-c")
        if index + 1 < len(args):
            return check_command(args[index + 1], transcript_path)
    if program == "eval":
        return check_command(" ".join(args), transcript_path)
    if program == "git":
        sub, sub_args, cwd = git_subcommand(args)
        if sub == "push":
            return check_push(sub_args, cwd)
        if sub in ("commit", "merge") and current_branch(cwd) == "main":
            return f"pas de {sub} sur main, travailler sur une branche."
    if program == "gh":
        return check_gh(args, transcript_path)
    return None


def check_command(command, transcript_path=None):
    for segment in segments(tokenize(command)):
        reason = check_segment(segment, transcript_path)
        if reason:
            return reason
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        command = payload["tool_input"]["command"]
    except (json.JSONDecodeError, KeyError, TypeError):
        print("garde-git : entrée illisible, commande non vérifiée.", file=sys.stderr)
        return 0

    TOP_LEVEL_COMMAND["value"] = command
    reason = check_command(command, payload.get("transcript_path"))
    if reason:
        print(PREFIX + reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
