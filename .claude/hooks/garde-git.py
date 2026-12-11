"""PreToolUse hook on Bash: refuse the commands forbidden by CLAUDE.md.

Claude Code sends the tool call as JSON on stdin. Exit code 2 blocks the
command and the stderr message is sent back to the agent; exit code 0 lets
it run.

Blocked: push to main, forced push, commit on main, reading a .env file,
merging a PR (only the human merges).
"""

import json
import re
import shlex
import subprocess
import sys

PREFIX = "Bloqué par le hook garde-git : "
OPERATORS = {"&&", "||", ";", "|", "&", ";;", "|&"}
ENV_FILE = re.compile(r"^\.env(\..+)?$")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PROTECTED = {"main", "refs/heads/main"}


def tokenize(command):
    """Split a shell command into tokens, keeping quoted strings whole."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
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
    positionals = [a for a in args if not a.startswith("-")]
    refspecs = positionals[1:]
    for refspec in refspecs:
        if refspec.startswith("+"):
            return "pas de push forcé."
        destination = refspec.split(":")[-1]
        if destination in PROTECTED:
            return "pas de push vers main, passer par une branche et une PR."
    if not refspecs and current_branch(cwd) == "main":
        return "pas de push depuis main, passer par une branche et une PR."
    return None


def check_segment(tokens):
    while tokens and ASSIGNMENT.match(tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return None

    for token in tokens:
        name = token.rsplit("/", 1)[-1]
        if ENV_FILE.match(name):
            return "pas de lecture ni de manipulation de fichier .env."

    program, args = tokens[0], tokens[1:]
    if program == "git":
        sub, sub_args, cwd = git_subcommand(args)
        if sub == "push":
            return check_push(sub_args, cwd)
        if sub == "commit" and current_branch(cwd) == "main":
            return "pas de commit sur main, créer une branche d'abord."
    if program == "gh" and args[:2] == ["pr", "merge"]:
        return "seul l'humain fusionne une PR, après relecture du diff."
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        command = payload["tool_input"]["command"]
    except (json.JSONDecodeError, KeyError, TypeError):
        print("garde-git : entrée illisible, commande non vérifiée.", file=sys.stderr)
        return 0

    for segment in segments(tokenize(command)):
        reason = check_segment(segment)
        if reason:
            print(PREFIX + reason, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
