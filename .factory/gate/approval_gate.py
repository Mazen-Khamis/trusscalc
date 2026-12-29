# Shipped by the AI Software Factory. Protected content of the project: it changes
# only through a change to the default branch that is itself verified and approved.
#
# This file is a copy of the module factory.merge_rule of the factory, written by
# tools/make_gate_script.py. The job `approval-gate` runs it; the core runs the
# module. Do not edit it here.
#
"""The rule for a merge: one rule, one implementation.

Specifications: docs/03-architecture/spec/github-and-ci.md, section 6.2, steps 3 to 7;
record formats, section 6, "Rule for a merge"; ADR-0004; ADR-0005; ADR-0006.

This module decides whether a change may be merged. It is used in two places:

    the core            before a merge (factory.merge), with the stored bundle
                        and trusted root of the evidence
    `approval-gate`     in the project, as the copy `.factory/gate/approval_gate.py`
                        on the default branch, with the attestation asked online

Both run this very text, so both decide the same way. For that reason the
module uses the standard library and PyYAML only and imports nothing else of
the factory. `tools/make_gate_script.py` writes the copy; a test fails if the
copy differs. How it finds `git`, `ssh-keygen` and `gh` is the rule of
`factory.programs`, held here as a text of its own (issue #184).

What it trusts, and where it takes it from:

    list of signers, approvers     the default branch (`trusted_dir` at `trusted_ref`)
    head of the default branch     the same checkout
    head of the pull request       the caller: the event of the gate, or the pull request
    approval, rejection            a commit of the records branch signed with a human
                                   key of an approver
    approved test state            the approval of states, signed by a human, that the
                                   work order of the evidence starts from
    result of the verification     `result.json` with its attestation, verified with `gh`
    attempts of the verification   the runs of `verify-trusted`, asked through `gh`

The evidence record and the work order are signed with the recording key only.
Nothing is taken from them without a second source: the result file must carry
an attestation of `verify-trusted` of this repository, and the test state must
be the one a human approved. A stolen recording key therefore passes nothing.

Sessions (ADR-0013, proposed with RC-005): a grant, signed by a human approver,
names the public key of a session. From the commit after the grant on, that
key is a permitted signer of the records branch, `<grant id>@role-session`,
for the approval and the rejection of a change and the end of its own session
only; a line of the list of signers never names a session. An approval or a
rejection signed by a session key counts only under the signed policy
`.factory/policy.yaml` of the default branch, which the grant and the record
name by its hash, given before `valid_until` of the grant, within its count and
before any end record of the session on the branch: the end stops the signing,
not what was signed before it (RC-023). An approval must also be checked before
`valid_until`, a rejection stands once given (RC-005, O-8 as the human corrected
it on 6 Dec 2026). Such a record fails alone; the branch stays valid.

Sessions at the start of the server (ADR-0022, decisions b and d; RC-018): a
policy that names `projects` may also let a session sign the approval of a
task's states, the approval of a plan and the decision on a blocker. Every
policy allows at most twelve hours and fifty approvals, four hours and ten
approvals where it sets no bound (RC-020). Each counts only if the policy lists its kind, the project and,
for a plan, the plan and a budget per plan the plan stays within; like a
rejection it must be given before `valid_until` and before any end record, and
it then stands. A plan control the core writes in a session names it and counts
toward its count (RC-019). The owner commit of a draft may carry the signature
of a session key instead of the owner's (ADR-0009, point 2, as added to by
ADR-0022, decision 1); `check_owner_change` then reads the records branch.
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

VERIFY_WORKFLOW = "verify-trusted.yml"
VERIFY_WORKFLOW_PATH = f".github/workflows/{VERIFY_WORKFLOW}"
GH_MINIMUM = (2, 102, 0)
FRAME_PATH = ".factory/frame.yaml"
SIGNERS_PATH = ".factory/allowed_signers"
# ADR-0009: a branch of this name is judged as a change of the owner. The name grants nothing by itself.
OWNER_BRANCH = re.compile(r"owner/[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
OWNER_RESULT = "factory/owner-result/1"
# What an owner change may not touch: the workflows, and the folders of the files the factory ships (ADR-0008).
OWNER_MAY_NOT_TOUCH = (".github/", ".factory/gate/", ".factory/verify/", ".factory/agent/")
# How long the gate waits for the run of verify-trusted that started with the same event, in seconds.
OWNER_WAIT = 360
_ARTIFACT = re.compile(r"(requirements|tasks)/((?:REQ|TASK)-\d{4})\.yaml")
EVIDENCE_FILES = ("bundle.jsonl", "evidence.yaml", "result.json", "trusted_root.jsonl")

ROLE_HUMAN, ROLE_FACTORY, ROLE_SESSION = "human", "factory", "session"
_ROLE_SUFFIX = {"@role-human": ROLE_HUMAN, "@role-factory": ROLE_FACTORY, "@role-session": ROLE_SESSION}
# kind of record -> the roles whose key may sign it (ADR-0013, point 3)
ROLES_OF_KIND = {"approval": (ROLE_HUMAN, ROLE_SESSION), "rejection": (ROLE_HUMAN, ROLE_SESSION),
                 "decision": (ROLE_HUMAN, ROLE_SESSION),                    # a session decision counts under ADR-0022 only
                 "grant": (ROLE_HUMAN,), "session-end": (ROLE_SESSION,),
                 "workorder": (ROLE_FACTORY,), "run": (ROLE_FACTORY,), "evidence": (ROLE_FACTORY,), "blocker": (ROLE_FACTORY,),
                 "plan-control": (ROLE_FACTORY,),                         # pause and resumption of a plan (RC-015, proposed)
                 "role-run": (ROLE_FACTORY,), "review": (ROLE_FACTORY,),  # a role holds no key (RC-016, ADR-0020, proposed)
                 "stop": (ROLE_FACTORY,)}                                 # why a plan or a run stopped; no rule reads it (ADR-0024)
# The policy of the project for sessions (ADR-0013, point 1): a file of the default branch, signed as a file by a human
# approver in this namespace. Every session stays within these bounds, whatever the policy says.
POLICY_PATH = ".factory/policy.yaml"
POLICY_SIGNATURE_PATH = ".factory/policy.yaml.sig"
POLICY_NAMESPACE = "factory-policy"
# The bounds of a policy, and what it means without `max_hours` or `max_approvals` (FR-171 as reworded by RC-020).
LONGEST_SESSION_HOURS, MOST_SESSION_APPROVALS = 12, 50
DEFAULT_SESSION_HOURS, DEFAULT_SESSION_APPROVALS = 4, 10
SESSION_KINDS = ("change", "plan-change")                       # what a policy may let a session approve (RC-015, proposed)
# A policy that names `projects` is one of ADR-0022: it may list these kinds as well.
SERVER_SESSION_KINDS = ("states", "plan", "decision", "plan-control")
_PROJECT = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
# What the owner commit of a draft adds (draft.approval_problems); a change signed in a session adds nothing else.
DRAFT_FOLDERS = ("requirements/", "tasks/", "tests/acceptance/", "plans/", ".factory/intents/")
# What a word of `approves` lets a session sign, and the kinds of record that count toward the count of a session.
KIND_WORDS = {"change": "decide on a change", "states": "approve the states of a task", "plan": "approve a plan",
              "decision": "decide on a blocker"}
COUNTED_KINDS = ("approval", "rejection", "decision", "plan-control")
_PLAN = re.compile(r"^PLN-\d{8}T\d{6}Z-[0-9a-f]{6}$")
# The criteria of grade 1 (FR-183, SR-052; RC-015, ADR-0019, proposed): an approval the core signs with the session key
# names every one of them as checked. The gate checks the ones it can see again and refuses the approval alone otherwise.
GRADE_CRITERIA = ("evidence_passed_for_head", "plan_approval_covers_task", "within_allowed_paths", "within_budget",
                  "no_dependency", "no_acceptance_test", "no_workflow_file", "nothing_under_factory", "no_state_file",
                  "no_blocking_finding")
# The reviewing roles the factory runs (RC-016, ADR-0020, point 4, proposed): a grade 1 approval needs a review `ok` of each
# one the plan's team names, for exactly the head, before the approval. The catalog (factory.roles) marks the same ones built.
REVIEWING_ROLES = ("reviewer", "security-engineer")
DEPENDENCY_FILES = ("pyproject.toml", "setup.py", "setup.cfg", "poetry.lock", "uv.lock", "Pipfile", "Pipfile.lock",
                    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.toml", "Cargo.lock", "go.mod", "go.sum",
                    ".gitmodules")
TEST_SETUP_FILES = ("conftest.py", "pytest.ini", "tox.ini", "noxfile.py", ".gitattributes")   # they change how the acceptance tests run
STATE_FOLDERS = ("plans/", "tasks/", "requirements/")           # what a plan task may never change: limits, budgets, requirements
_TASK = re.compile(r"^TASK-\d{4}$")

_COMMIT = re.compile(r"[0-9a-f]{40}")
_ID = r"\d{8}T\d{6}Z-[0-9a-f]{6}"
_PATHS = (
    ("approval", re.compile(rf"^approvals/states/(APR-{_ID})\.yaml$")),
    ("approval", re.compile(rf"^approvals/changes/[0-9a-f]{{40}}/(APR-{_ID})\.yaml$")),
    ("rejection", re.compile(rf"^rejections/changes/[0-9a-f]{{40}}/(REJ-{_ID})\.yaml$")),
    ("workorder", re.compile(rf"^workorders/(WO-{_ID})\.yaml$")),
    ("run", re.compile(rf"^runs/(RUN-{_ID})\.yaml$")),
    ("blocker", re.compile(rf"^blockers/(BLK-{_ID})\.yaml$")),
    ("decision", re.compile(rf"^decisions/(DEC-{_ID})\.yaml$")),
    ("grant", re.compile(rf"^sessions/(SES-{_ID})\.yaml$")),
    ("session-end", re.compile(rf"^sessions/ends/(END-{_ID})\.yaml$")),
    ("plan-control", re.compile(rf"^plan-controls/(PLC-{_ID})\.yaml$")),
    ("role-run", re.compile(rf"^role-runs/(RR-{_ID})\.yaml$")),
    ("review", re.compile(rf"^reviews/(REV-{_ID})\.yaml$")),
    ("stop", re.compile(rf"^stops/(STP-{_ID})\.yaml$")),
)
_EVIDENCE_PATH = re.compile(rf"^evidence/(EV-{_ID})/evidence\.yaml$")
_GOOD_SIGNATURE = re.compile(r'^Good "git" signature for (\S+) with \S+ key \S+\s*$', re.MULTILINE)
_KEY_TYPE = re.compile(r"^(ssh-|ecdsa-|sk-)")
# Options of a line of allowed_signers. A time must be whole and in UTC: without the Z, ssh-keygen reads local time.
_SIGNER_OPTION = re.compile(r'namespaces="[^",]*"|valid-(after|before)="\d{14}Z"')
# A committer time may lie at most this many seconds after the UTC time of the check (ADR-0008, point 2).
FUTURE_TOLERANCE = 600
_FILE_MODE = "100644"


class GitHubError(Exception):
    """GitHub, or its command line, did not do what was asked."""


class RuleError(Exception):
    """Something the rule relies on cannot be trusted: the records branch, the list of signers, the frame."""


@dataclass(frozen=True)
class Entry:
    """One record of the records branch, with the commit that added it and the signer of that commit."""
    kind: str
    id: str
    path: str
    commit: str
    signer: str
    data: dict[str, Any]
    time: int = 0                                     # committer time of the commit, seconds since the epoch, UTC


@dataclass(frozen=True)
class Attempts:
    """The attempts of all runs of `verify-trusted` named for one pull request and head."""
    state: str                                        # "none", "in progress" or "completed"
    attempts: tuple[tuple[int, int, str], ...] = ()   # (run, attempt, conclusion), completed ones
    waiting: tuple[int, ...] = ()                     # runs with an attempt that has not completed
    run_id: int = 0                                   # the latest run
    attempt: int = 0                                  # its latest attempt
    url: str = ""

    @property
    def passed(self) -> bool:
        """The rule on attempts: every completed attempt of every run succeeded."""
        return self.state == "completed" and bool(self.attempts) and all(c == "success" for _, _, c in self.attempts)


@dataclass(frozen=True)
class Decision:
    """What the rule says for one head. `reasons` is empty exactly if it passed."""
    passed: bool
    reasons: tuple[str, ...] = ()
    approval: str | None = None
    evidence: str | None = None


# ------------------------------------------------------------------ programs

WINDOWS = sys.platform == "win32"


def _program(name: str) -> str:
    """The absolute path of a program from `PATH`, never one of the current folder, whose files an agent may have written. The
    same rule as `factory.programs.program`; a name with a folder is returned as it is.

    Raises FileNotFoundError, never RuleError: a program that is missing ends the check, and is no reason why one record,
    such as a rejection, does not count.
    """
    return name if os.path.dirname(name) else _find(name, os.environ.get("PATH", ""))


@lru_cache
def _find(name: str, path: str) -> str:
    file = f"{name}.exe" if WINDOWS and not os.path.splitext(name)[1] else name
    for folder in path.split(os.pathsep):
        found = os.path.join(folder, file)
        if (Path(folder).is_absolute() and os.path.isfile(found) and os.access(found, os.X_OK)
                and not os.path.samefile(folder, os.curdir)):
            return found
    raise FileNotFoundError(f"{file} is in no folder of PATH; the current folder and relative entries of PATH do not count")


# ----------------------------------------------------------------------- git

def _git(folder: Path | str, *args: str) -> subprocess.CompletedProcess:
    # UTC: Git compares the time of a commit with valid-before of a signer in the local time zone.
    return subprocess.run([_program("git"), "-C", str(folder), *args], env=dict(os.environ, LC_ALL="C", TZ="UTC"),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").strip()


def _absolute(path: Path | str) -> Path:
    """The path as an absolute one, from the working directory of this process.

    Every Git command here runs with `-C <repository>`. A relative path in a
    Git option, like the list of signers, would be read from that repository
    and not from where the caller stands; Git then verifies a signature but
    finds no principal for it.
    """
    return Path(os.path.abspath(path))


def _show(folder: Path | str, commit: str, path: str) -> bytes:
    result = _git(folder, "show", f"{commit}:{path}")
    if result.returncode != 0:
        raise RuleError(f"{path} cannot be read at commit {commit}")
    return result.stdout


# ------------------------------------------------------------------- signers

def role_of(principal: str) -> str:
    """Role of a principal, from its suffix. Raises ValueError for any other principal."""
    for suffix, role in _ROLE_SUFFIX.items():
        if principal.endswith(suffix) and len(principal) > len(suffix):
            return role
    raise ValueError(f"principal {principal!r} ends with none of @role-human, @role-factory and @role-session")


def session_signer_line(grant: Entry) -> bytes:
    """The line of the list of signers a grant adds: the session key, for Git's namespace only (ADR-0013, point 3)."""
    key_type, key = grant.data["session_key"].split()[:2]
    return f'{grant.id}@role-session namespaces="git" {key_type} {key}\n'.encode("utf-8")


def parse_signers(text: bytes) -> dict[str, str]:
    """allowed_signers -> {base64 public key: principal}. Strict: one principal per line, with a role, no pattern."""
    result: dict[str, str] = {}
    try:
        lines = text.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise ValueError("is not valid UTF-8") from None
    for number, line in enumerate(lines, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        tokens = line.split()
        at = next((i for i, t in enumerate(tokens) if i >= 1 and _KEY_TYPE.match(t)), None)
        if at is None or at + 1 >= len(tokens):
            raise ValueError(f"line {number}: no public key found")
        principal, options, key = tokens[0], tokens[1:at], tokens[at + 1]
        if any(c in principal for c in ",*?!"):
            raise ValueError(f"line {number}: exactly one principal without a pattern is allowed, not {principal!r}")
        for option in ",".join(options).split(","):
            if option and not _SIGNER_OPTION.fullmatch(option):
                raise ValueError(f"line {number}: the option {option!r} is not allowed; allowed are namespaces=\"…\" "
                                 "and valid-after or valid-before with a time in UTC, like valid-before=\"20261127120000Z\"")
        try:
            role = role_of(principal)
        except ValueError as exc:
            raise ValueError(f"line {number}: {exc}") from None
        if role == ROLE_SESSION:
            raise ValueError(f"line {number}: {principal} is a session; a session key is granted on the records branch, never listed")
        if key in result and result[key] != principal:
            raise ValueError(f"line {number}: the same key is listed for {result[key]} and {principal}")
        result[key] = principal
    if not result:
        raise ValueError("names no signer")
    return result


# ------------------------------------------------------------ records branch

def read_records(records_dir: Path | str, ref: str, signers_file: Path | str, approvers: tuple[str, ...],
                 now: int | None = None) -> list[Entry]:
    """Check the whole records branch and return its records, oldest first (section 6.2, step 3).

    Every commit has exactly one parent, the first one none. Every commit only
    adds files, with rename detection off, and adds exactly one record. Every
    commit carries a good signature of a key on the list of signers, and the
    role of that key is the role that writes this kind of record; a human
    signer must be an approver. The committer time of every commit is later
    than that of its parent, so that a commit cannot be dated back to a time at
    which a key that was retired with `valid-before` still counted, and not
    more than FUTURE_TOLERANCE seconds after `now`, the UTC time of this check
    (ADR-0008, point 2; section 8.4). Raises RuleError with the commit and the
    reason.

    The paths are made absolute first: Git runs inside `records_dir`, and a
    relative path of the list of signers in a Git option would be read from there.
    """
    records_dir, signers_file = _absolute(records_dir), _absolute(signers_file)
    now = int(time.time()) if now is None else now
    listed = _git(records_dir, "rev-list", "--topo-order", "--reverse", "--parents", "--timestamp", ref)
    if listed.returncode != 0:
        raise RuleError(f"the records branch cannot be read: {_text(listed.stderr) or 'no such reference'}")
    entries: list[Entry] = []
    seen: dict[str, str] = {}
    times: dict[str, int] = {}
    with tempfile.TemporaryDirectory(prefix="factory-signers-") as tmp:
        # The list of the default branch, plus one line per grant that lies earlier on the branch (ADR-0013, point 3).
        signers = Path(tmp) / "allowed_signers"
        signers.write_bytes(signers_file.read_bytes())
        for index, line in enumerate(_text(listed.stdout).splitlines()):
            stamp, commit, *parents = line.split()
            times[commit] = int(stamp)
            if index == 0 and parents:
                raise RuleError(f"records commit {commit}: the first commit of the branch must have no parent")
            if index > 0 and len(parents) != 1:
                raise RuleError(f"records commit {commit}: has {len(parents)} parents; every commit must have exactly one")
            if parents and parents[0] in times and times[commit] <= times[parents[0]]:
                raise RuleError(f"records commit {commit}: its committer time {times[commit]} is not later than that of its parent "
                                f"({times[parents[0]]}); the times of the records branch must only increase")
            if times[commit] > now + FUTURE_TOLERANCE:
                raise RuleError(f"records commit {commit}: its committer time {times[commit]} lies in the future, more than "
                                f"{FUTURE_TOLERANCE} seconds after the time of this check ({now})")
            try:
                entry = _check_commit(records_dir, commit, index == 0, signers, approvers, times[commit])
            except RuleError as exc:
                raise RuleError(f"records commit {commit}: {exc}") from None
            if entry is None:
                continue
            if entry.id in seen:
                raise RuleError(f"records commit {commit}: the identifier {entry.id} was already used in commit {seen[entry.id]}")
            seen[entry.id] = commit
            entries.append(entry)
            if entry.kind == "grant":
                signers.write_bytes(signers.read_bytes() + session_signer_line(entry))
    if not listed.stdout.strip():
        raise RuleError("the records branch has no commit")
    return entries


def _check_commit(records_dir: Path | str, commit: str, first: bool, signers_file: Path | str,
                  approvers: tuple[str, ...], time_of_commit: int = 0) -> Entry | None:
    raw = _git(records_dir, "diff-tree", "--no-renames", "-r", "--root", "--no-commit-id", "-z", commit)
    if raw.returncode != 0:
        raise RuleError(f"its changes cannot be read: {_text(raw.stderr)}")
    fields = raw.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    added: list[str] = []
    for meta, path in zip(fields[0::2], fields[1::2]):
        _, new_mode, _, _, status = meta.lstrip(":").split(" ")
        if status != "A":
            raise RuleError(f"changes {path} (status {status}); a commit may only add files")
        if new_mode != _FILE_MODE:
            raise RuleError(f"adds {path} with mode {new_mode}; only regular files ({_FILE_MODE}) are allowed")
        added.append(path)
    if not added:
        raise RuleError("adds no file")

    verified = _git(records_dir, "-c", "gpg.format=ssh", "-c", f"gpg.ssh.allowedSignersFile={signers_file}",
                    "-c", "gpg.minTrustLevel=fully", "verify-commit", commit)
    output = _text(verified.stderr + b"\n" + verified.stdout)
    match = _GOOD_SIGNATURE.search(output)
    if verified.returncode != 0 or not match:
        detail = output.splitlines()[0] if output else "the commit is not signed"
        raise RuleError(f"has no good signature of a permitted signer: {detail}")
    principal = match.group(1)
    try:
        role = role_of(principal)
    except ValueError as exc:
        raise RuleError(str(exc)) from None

    if first:
        if added != ["README.md"]:
            raise RuleError("the first commit of the branch must add only README.md")
        if role != ROLE_FACTORY:
            raise RuleError(f"the first commit must be signed with the recording key, not by {principal}")
        return None

    kind, record_path = _record_of(added)
    try:
        data = yaml.safe_load(_show(records_dir, commit, record_path).decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        raise RuleError(f"{record_path} is not valid YAML") from None
    if not isinstance(data, dict) or not isinstance(data.get("id"), str):
        raise RuleError(f"{record_path} is not a record")
    if data.get("schema") != f"factory/{kind}/1":
        raise RuleError(f"{record_path}: holds the schema {data.get('schema')}, but the path is that of kind {kind}")
    name = record_path.split("/")[1] if kind == "evidence" else Path(record_path).stem
    if name != data["id"]:
        raise RuleError(f"{record_path}: the identifier {data['id']} does not fit the path")
    if kind in ("approval", "rejection"):
        problem = _cover_problem(kind, record_path, data)
        if problem:
            raise RuleError(f"{record_path}: {problem}")

    if role not in ROLES_OF_KIND[kind]:
        raise RuleError(f"{record_path}: a record of kind {kind} must be signed with a key of role "
                        f"{' or '.join(ROLES_OF_KIND[kind])}, but the commit is signed by {principal}")
    if role == ROLE_FACTORY:
        if data.get("by") != "factory":
            raise RuleError(f"{record_path}: field 'by' is {data.get('by')}, but the commit is signed with the recording key")
    elif data.get("by") != principal:
        raise RuleError(f"{record_path}: field 'by' is {data.get('by')}, but the commit is signed by {principal}")
    elif role == ROLE_HUMAN and principal not in approvers:
        raise RuleError(f"{record_path}: {principal} is not an approver in the frame of the project")
    elif role == ROLE_SESSION and (problem := _session_problem(kind, principal, data)):
        raise RuleError(f"{record_path}: {problem}")
    return Entry(kind, data["id"], record_path, commit, principal, data, time_of_commit)


def _session_problem(kind: str, principal: str, data: dict[str, Any]) -> str | None:
    """Why a record signed with a session key is not one the key may sign, or None (ADR-0013, point 3)."""
    grant_id = principal.rsplit("@", 1)[0]
    if data.get("session") != grant_id:
        return f"names the session {data.get('session')}, but the commit is signed with the key of {grant_id}"
    return None


def _record_of(added: list[str]) -> tuple[str, str]:
    """Kind and record file of the one record a commit adds."""
    if len(added) == 1:
        for kind, pattern in _PATHS:
            if pattern.match(added[0]):
                return kind, added[0]
        raise RuleError(f"adds {added[0]}, which is not the path of a record")
    folders = {p.rsplit("/", 1)[0] for p in added if "/" in p}
    names = tuple(sorted(p.rsplit("/", 1)[-1] for p in added))
    if len(folders) == 1 and len(added) == len(EVIDENCE_FILES) and names == EVIDENCE_FILES:
        record_path = f"{folders.pop()}/evidence.yaml"
        if _EVIDENCE_PATH.match(record_path):
            return "evidence", record_path
    raise RuleError(f"adds {len(added)} files; a commit must add exactly one record: "
                    "one file, or one evidence folder with its four files")


def _cover_problem(kind: str, record_path: str, data: dict[str, Any]) -> str | None:
    """Why what an approval or a rejection covers does not fit its path, or None."""
    covers = data.get("covers")
    if not isinstance(covers, list) or not covers or not all(isinstance(c, dict) for c in covers):
        return "has no entries in 'covers'"
    under_commit = record_path.split("/")[1] == "changes"
    is_change = covers[0].get("kind") == "change"
    if under_commit != is_change:
        return "what it covers does not fit the folder it lies in"
    if is_change:
        if len(covers) != 1:
            return "must cover exactly one change"
        if record_path.split("/")[2] != covers[0].get("commit"):
            return f"lies under the commit {record_path.split('/')[2]}, but names the commit {covers[0].get('commit')}"
    elif kind == "rejection":
        return "a rejection must cover a change"
    return None


# ------------------------------------------------ the grade of a change (RC-015, proposed)

def _under(path: str, folders) -> bool:
    return any(path == folder.rstrip("/") or path.startswith(folder if folder.endswith("/") else folder + "/") for folder in folders)


def path_criteria(changed: list[str], allowed_paths: list[str], acceptance_paths: list[str]) -> dict[str, str | None]:
    """The criteria of grade 1 on the changed paths of a pull request: criterion -> None if it holds, else why not (FR-183).

    Fail closed: a dependency file is one of DEPENDENCY_FILES or a `requirements*`,
    `constraints*` list, anywhere in the tree; an acceptance test is one the task
    names, anything under `tests/acceptance/`, or a file that changes how tests
    run (TEST_SETUP_FILES, anywhere); nothing under `.github/` (workflows and the
    actions they use), `.factory/`, `plans/`, `tasks/` or `requirements/` is ever
    a routine change.
    """
    def names(paths):
        return ", ".join(sorted(paths)[:5]) + (" and more" if len(paths) > 5 else "")

    def base(path):
        return path.rsplit("/", 1)[-1]

    outside = [p for p in changed if not _under(p, allowed_paths)]
    dependency = [p for p in changed if base(p) in DEPENDENCY_FILES
                  or (base(p).startswith(("requirements", "constraints")) and p.endswith((".txt", ".in")))]
    tests = [p for p in changed if p in acceptance_paths or _under(p, ["tests/acceptance/"]) or base(p) in TEST_SETUP_FILES]
    workflows = [p for p in changed if _under(p, [".github/"])]
    factory = [p for p in changed if _under(p, [".factory/"])]
    states = [p for p in changed if _under(p, STATE_FOLDERS)]
    return {
        "within_allowed_paths": (f"{len(outside)} changed path(s) outside the allowed paths {', '.join(allowed_paths)}: {names(outside)}"
                                 if outside else None) if changed else "the pull request changes nothing",
        "no_dependency": f"a dependency file changes: {names(dependency)}" if dependency else None,
        "no_acceptance_test": f"an acceptance test or a file the tests run with changes: {names(tests)}" if tests else None,
        "no_workflow_file": f"a file under .github/ changes: {names(workflows)}" if workflows else None,
        "nothing_under_factory": f"a file under .factory/ changes: {names(factory)}" if factory else None,
        "no_state_file": f"a file of the approved states changes: {names(states)}" if states else None,
    }


def _state_at(trusted_dir, commit: str, paths: list[str]) -> str:
    """The state identifier of files at a commit, as the core computes it (DR-005): mode, path and blob of each, hashed."""
    entries = []
    for path in paths:
        listed = _git(trusted_dir, "ls-tree", "-z", commit, "--", path)
        found = [i for i in listed.stdout.split(b"\0") if i and i.split(b"\t", 1)[1].decode("utf-8") == path]
        if listed.returncode != 0 or len(found) != 1:
            raise RuleError(f"{path} is not a file at {commit}")
        mode, kind, blob = found[0].split(b"\t", 1)[0].decode("ascii").split(" ")
        entries.append((mode, path, blob))
    rows = sorted(entries, key=lambda e: e[1].encode("utf-8"))
    return "sha256:" + hashlib.sha256("".join(f"{m}\t{p}\t{b}\n" for m, p, b in rows).encode("utf-8")).hexdigest()


def _grade_problems(approval: Entry, records: list[Entry], by_id: dict[str, Entry], trusted_dir, default_head: str,
                    policy: dict | None, gh, pull_request: int) -> list[str]:
    """Why an approval of grade 1 does not count (SR-052, proposed); empty if every condition the gate can see holds.

    The core signed it with the session key under a plan: the plan approval
    must lie before it, signed by a human or in a session where it counts
    (checked by the caller, ADR-0022), and cover the task at its current
    states; the policy must allow `plan-change` for the plan and the grant
    must name it; the changed paths of the pull request must stay within the
    allowed paths of the task and touch nothing a routine change may not.
    """
    data = approval.data
    problems = []
    if role_of(approval.signer) != ROLE_SESSION:
        return ["a grade is given by the core with a session key only; a human approves without a grade"]
    if data.get("grade") != 1 or set(data.get("criteria") or ()) != set(GRADE_CRITERIA):
        problems.append("a graded approval has grade 1 and names every criterion of grade 1 as checked")
    plan_id = data.get("plan")
    grant = next(r for r in records if r.kind == "grant" and r.id == data["session"])
    if policy is not None:
        session = policy["session"]
        if "plan-change" not in session["approves"]:
            problems.append("the policy does not allow a session to approve a change under a plan")
        elif session.get("plans") != "all" and plan_id not in (session.get("plans") or []):
            problems.append(f"the policy does not allow a session to approve changes under the plan {plan_id}")
    if plan_id not in grant.data.get("plans", []):
        problems.append(f"the grant {grant.id} does not name the plan {plan_id}")
    evidence = by_id.get(data["covers"][0].get("evidence"))
    order = by_id.get(evidence.data["work_order"]) if evidence is not None and evidence.kind == "evidence" else None
    if order is None or order.kind != "workorder":
        return problems + ["the evidence and the work order of the change are not on the records branch"]
    task = order.data["task"]
    approved = by_id.get(order.data["starts_from"]["approval"])
    if approved is None or approved.kind != "approval" or approved.data.get("plan") != plan_id:      # by a human or a session
        problems.append(f"the approval of states {order.data['starts_from']['approval']} of the work order is not the approval "
                        f"of the plan {plan_id}")
    elif records.index(approved) >= records.index(approval):
        problems.append(f"the approval of the plan {approved.id} does not lie before the approval on the records branch")
    else:
        problems += _cover_gaps(approved, trusted_dir, default_head, task)
    try:
        task_file = _yaml_at(Path(trusted_dir), default_head, f"tasks/{task}.yaml")
        plan_file = _yaml_at(Path(trusted_dir), default_head, f"plans/{plan_id}.yaml")
        changed = gh.pull_request_files(pull_request)
    except (RuleError, GitHubError, yaml.YAMLError) as exc:
        return problems + [f"the task, the plan or the changed paths of the pull request cannot be read: {exc}"]
    problems += _review_gaps(approval, records, evidence.data["implementation_commit"], plan_file.get("team") or [])
    acceptance = list(task_file.get("acceptance_tests", [])) + list(task_file.get("test_support", []))
    for criterion, problem in path_criteria(changed, task_file["allowed_paths"], acceptance).items():
        if problem:
            problems.append(f"{criterion}: {problem}")
    return problems


def _review_gaps(approval: Entry, records: list[Entry], head: str, team: list) -> list[str]:
    """Why the reviews the team requires for the head do not lie before the approval, or request changes (ADR-0020, point 4)."""
    problems = []
    before = records[:records.index(approval)]
    for role in (entry.get("role") for entry in team if entry.get("role") in REVIEWING_ROLES):
        reviews = [r for r in before if r.kind == "review" and r.data.get("role") == role and r.data.get("head") == head]
        if not reviews:
            problems.append(f"no_blocking_finding: no review of the role {role} for the head {head} lies before the approval")
        elif reviews[-1].data.get("verdict") != "ok":
            problems.append(f"no_blocking_finding: the review {reviews[-1].id} of the role {role} requests changes for the head {head}")
    return problems


def _cover_gaps(approved: Entry, trusted_dir, default_head: str, task: str) -> list[str]:
    """Why the approval of the plan does not cover the task at its current states on the default branch."""
    try:
        task_file = _yaml_at(Path(trusted_dir), default_head, f"tasks/{task}.yaml")
        current = {"requirement": _state_at(trusted_dir, default_head, [f"requirements/{task_file['requirement']}.yaml"]),
                   "task": _state_at(trusted_dir, default_head, [f"tasks/{task}.yaml"]),
                   "tests": _state_at(trusted_dir, default_head, [*task_file["acceptance_tests"], *task_file.get("test_support", [])])}
    except (RuleError, yaml.YAMLError, KeyError, TypeError) as exc:
        return [f"the states of {task} cannot be read at the head of the default branch: {exc}"]
    refs = {"requirement": task_file["requirement"], "task": task, "tests": task}
    gaps = []
    for kind, state in current.items():
        covered = [c for c in approved.data["covers"] if c.get("kind") == kind and c.get("ref") == refs[kind]]
        if len(covered) != 1 or covered[0].get("state") != state:
            gaps.append(f"the approval of the plan {approved.id} does not cover the {kind} of {task} in its current state")
    return gaps


# -------------------------------------------------- verification on GitHub

def run_name(pull_request: int, head: str) -> str:
    """The name `verify-trusted` gives its run for a pull request and its head (section 4.2)."""
    return f"verify-trusted pr-{pull_request} {head}"


def signer_identity(repo: str, default_branch: str) -> str:
    """The exact identity of the workflow that may sign a result file (section 6.1, step 3)."""
    return f"https://github.com/{repo}/{VERIFY_WORKFLOW_PATH}@refs/heads/{default_branch}"


def attempts_of(gh, pull_request: int, head: str) -> Attempts:
    """Find the runs of `verify-trusted` for a pull request and head by their run name, with every attempt.

    Neither the field `head_sha` of a run nor its field `pull_requests` is used
    (section 6.1, step 1). `gh` needs `workflow_runs(workflow)` and
    `run_attempt(run_id, attempt)`.
    """
    name = run_name(pull_request, head)
    runs = [r for r in gh.workflow_runs(VERIFY_WORKFLOW) if r.get("display_title") == name]
    if not runs:
        return Attempts("none")
    runs.sort(key=lambda r: (r.get("created_at", ""), r["id"]))
    attempts: list[tuple[int, int, str]] = []
    waiting: list[int] = []
    latest_url = ""
    for run in runs:
        for number in range(1, int(run.get("run_attempt", 1)) + 1):
            attempt = gh.run_attempt(run["id"], number)
            if attempt.get("status") != "completed":
                waiting.append(run["id"])
                continue
            attempts.append((run["id"], number, attempt.get("conclusion") or "none"))
            latest_url = attempt.get("html_url", latest_url)
    last = runs[-1]
    if waiting:
        return Attempts("in progress", tuple(attempts), tuple(sorted(set(waiting))), last["id"],
                        int(last.get("run_attempt", 1)), latest_url)
    return Attempts("completed", tuple(attempts), (), last["id"], int(last.get("run_attempt", 1)), latest_url)


def certificate_problem(attestation: dict[str, Any], identity: str, repository_id: int | str, run_uri: str) -> str | None:
    """Why the certificate of one verified attestation is not that of this verification run, or None."""
    try:
        certificate = attestation["verificationResult"]["signature"]["certificate"]
    except (KeyError, TypeError):
        return "the verified attestation has no certificate"
    expected = {
        "subjectAlternativeName": identity,
        "sourceRepositoryIdentifier": str(repository_id),
        "runInvocationURI": run_uri,
        "runnerEnvironment": "github-hosted",
    }
    for field, value in expected.items():
        if str(certificate.get(field)) != value:
            return f"its certificate has {field} = {certificate.get(field)}, expected {value}"
    return None


# ------------------------------------------------------------------ the rule

def check_merge(records_dir: Path | str, trusted_dir: Path | str, head: str, allowed_signers: Path | str, gh, *,
                pull_request: int, records_ref: str = "HEAD", trusted_ref: str = "HEAD",
                stored_attestation: bool = False, now: int | None = None) -> Decision:
    """Whether the commit `head` of the pull request may be merged (section 6.2, steps 3 to 8).

    `records_dir` is a repository that holds the records branch at `records_ref`;
    `trusted_dir` one that holds the default branch at `trusted_ref`;
    `allowed_signers` the file with the list of signers of that default branch.
    `gh` answers `repository()`, `gh_version()`, `workflow_runs()`,
    `run_attempt()` and `attestation_verify()`.

    With `stored_attestation` the result file is verified with the bundle and
    the trusted root stored in the evidence, as the core does before a merge;
    without it, the attestation is asked from GitHub, as `approval-gate` does.
    Everything else is the same.

    Passes only if no rejection that counts exists for the commit and one
    approval of the change satisfies every condition. An approval or a
    rejection signed by a session key counts only under the conditions of
    ADR-0013, point 4, at the UTC time `now` of this check; a rejection that
    fails them is ignored, one that holds them stands, as one of the human key
    does. The approval of states or of the plan the work order started from
    counts, if a session signed it, only under the same conditions and those
    of ADR-0022. Never raises for a refusal: the reasons are returned.
    """
    if not _COMMIT.fullmatch(head or ""):
        return Decision(False, (f"{head!r} is not a commit identifier",))
    records_dir, trusted_dir, allowed_signers = _absolute(records_dir), _absolute(trusted_dir), _absolute(allowed_signers)
    now = int(time.time()) if now is None else now
    try:
        records, default_head, approvers = _trusted_records(records_dir, records_ref, trusted_dir, trusted_ref, allowed_signers, now)
    except RuleError as exc:
        return Decision(False, (str(exc),))

    project = None
    if any(role_of(r.signer) == ROLE_SESSION for r in records):
        try:
            project = gh.repository()["full_name"]                 # the project a policy with `projects` must name (ADR-0022)
        except GitHubError as exc:
            return Decision(False, (f"GitHub could not be asked: {exc}",))

    def in_session(record: Entry) -> list[str]:
        return _session_problems(record, records, trusted_dir, default_head, allowed_signers, approvers, now, project)

    reasons: list[str] = []
    counting = []
    for rejection in (r for r in records if r.kind == "rejection" and r.data["covers"][0].get("commit") == head):
        try:
            problems = in_session(rejection)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            problems = [f"a record it relies on does not have the expected form ({type(exc).__name__}: {exc})"]
        if problems:                                       # a rejection of a session outside its grant or its policy does not count
            reasons += [f"{rejection.id} does not count: {problem}" for problem in problems]
        else:
            counting.append(rejection)
    if counting:
        return Decision(False, tuple(f"the commit {head} was rejected by {r.signer} with {r.id}: {r.data.get('reason')}"
                                     for r in counting))
    approvals = [r for r in records if r.kind == "approval" and r.path.startswith(f"approvals/changes/{head}/")]
    if not approvals:
        return Decision(False, (f"no approval of a change exists for the commit {head}",))

    try:
        version = tuple(gh.gh_version())
        if version < GH_MINIMUM:
            return Decision(False, (f"gh {'.'.join(map(str, version))} is older than "
                                    f"{'.'.join(map(str, GH_MINIMUM))}; attestations are not verified with it",))
        repository = gh.repository()
        attempts = attempts_of(gh, pull_request, head)
    except GitHubError as exc:
        return Decision(False, (f"GitHub could not be asked: {exc}",))

    by_id = {r.id: r for r in records}
    for approval in approvals:
        try:
            problems = in_session(approval)
            started = _started_from(approval, by_id)                          # a session may have approved it (ADR-0022)
            if started is not None:
                problems += [f"the approval {started.id} the work order started from does not count: {problem}"
                             for problem in in_session(started)]
            if "grade" in approval.data or "plan" in approval.data:           # signed by the core under a plan (SR-052, proposed)
                policy = _policy(trusted_dir, default_head, allowed_signers, approvers)[1]
                problems += _grade_problems(approval, records, by_id, trusted_dir, default_head, policy, gh, pull_request)
            more, evidence = _approval_problems(approval, by_id, records_dir, head, default_head, pull_request,
                                                repository, attempts, gh, stored_attestation)
            problems += more
        except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            problems, evidence = [f"a record it relies on does not have the expected form ({type(exc).__name__}: {exc})"], None
        if not problems:
            return Decision(True, (), approval.id, evidence)
        reasons += [f"{approval.id}: {problem}" for problem in problems]
    return Decision(False, tuple(reasons))


def _started_from(approval: Entry, by_id: dict[str, Entry]) -> Entry | None:
    """The approval of states or of the plan the work order of the approved change started from, if the records name one."""
    evidence = by_id.get(approval.data["covers"][0].get("evidence"))
    order = by_id.get(evidence.data["work_order"]) if evidence is not None and evidence.kind == "evidence" else None
    started = by_id.get(order.data["starts_from"]["approval"]) if order is not None and order.kind == "workorder" else None
    return started if started is not None and started.kind == "approval" else None


def _trusted_records(records_dir, records_ref, trusted_dir, trusted_ref, allowed_signers,
                     now: int) -> tuple[list[Entry], str, tuple[str, ...]]:
    """The checked records, the head of the default branch and its approvers, from the trusted checkout only."""
    resolved = _git(trusted_dir, "rev-parse", "--verify", "--quiet", f"{trusted_ref}^{{commit}}")
    if resolved.returncode != 0:
        raise RuleError(f"the default branch cannot be read at {trusted_ref}")
    default_head = _text(resolved.stdout)
    try:
        parse_signers(Path(allowed_signers).read_bytes())
    except OSError:
        raise RuleError("the list of signers of the default branch cannot be read") from None
    except ValueError as exc:
        raise RuleError(f"the list of signers of the default branch: {exc}") from None
    try:
        frame = yaml.safe_load(_show(trusted_dir, default_head, FRAME_PATH).decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        raise RuleError(f"{FRAME_PATH} of the default branch is not valid YAML") from None
    approvers = frame.get("approvers") if isinstance(frame, dict) else None
    if not isinstance(approvers, list) or not approvers or not all(isinstance(a, str) for a in approvers):
        raise RuleError(f"{FRAME_PATH} of the default branch names no approvers")
    return read_records(records_dir, records_ref, allowed_signers, tuple(approvers), now), default_head, tuple(approvers)


def _session_problems(record: Entry, records: list[Entry], trusted_dir, default_head: str, allowed_signers: Path,
                      approvers: tuple[str, ...], now: int, project: str | None = None) -> list[str]:
    """Why a record signed with a session key does not count (ADR-0013, point 4; ADR-0022, d); empty for one of a human.

    4.1 holds by construction: the signer `<grant id>@role-session` exists only
    through the line the grant of that identifier added, so the grant lies
    earlier on the branch, is signed by a human approver and names the key.
    Every record that names the session counts toward its count, but its end.
    Every record must lie on the branch before any end record of its session
    (RC-023) and carry a committer time not after `valid_until`. Only an
    approval of a change must also be checked before `valid_until`; every other
    record stands once given. `project` is the repository, owner/name, that a
    policy with `projects` must name.
    """
    if role_of(record.signer) != ROLE_SESSION:
        return []
    grant = next(r for r in records if r.kind == "grant" and r.id == record.data["session"])
    kind = _session_kind(record)
    problem, policy = _policy(trusted_dir, default_head, allowed_signers, approvers)            # 4.2 and 4.3
    if problem:
        problems = [problem]
    else:
        problems = _grant_problems(kind, grant, policy, project, record.data.get("policy"))
        problems += _scope_problems(record, kind, policy["session"], trusted_dir, default_head)
    problems += _time_problems(record, grant, records, now, stands=not (record.kind == "approval" and kind == "change"))
    counted = [r.id for r in records if r.kind in COUNTED_KINDS and r.data.get("session") == grant.id]  # 4.5
    if counted.index(record.id) >= grant.data["max_approvals"]:
        problems.append(f"the {record.kind} is number {counted.index(record.id) + 1} of the session {grant.id}, "
                        f"which may give {grant.data['max_approvals']} (every record that names the session counts, but its end)")
    return problems


def _session_kind(record: Entry) -> str:
    """The word of the policy's `approves` a record signed in a session needs (ADR-0013, point 3; ADR-0022, b)."""
    if record.kind == "approval" and record.data["covers"][0].get("kind") != "change":
        return "plan" if "plan" in record.data else "states"
    return {"approval": "change", "rejection": "change"}.get(record.kind, record.kind)


def _grant_problems(kind: str, grant: Entry, policy: dict, project: str | None, named: Any) -> list[str]:
    """Why the policy and the grant do not let a session sign this kind in this project; `named` is the policy the record names."""
    session, problems = policy["session"], []
    if not policy["hash"] == grant.data["policy"] == named:
        problems.append(f"the policy of the default branch is {policy['hash']}; the grant {grant.id} names "
                        f"{grant.data['policy']} and the record {named}")
    if kind not in session["approves"]:
        problems.append(f"the policy does not allow a session to {KIND_WORDS[kind]}")
    widened = "projects" in session
    if widened and session["projects"] != "all" and project not in session["projects"]:
        problems.append(f"the policy does not allow a session in the project {project or '(not known to this check)'}")
    longest = session.get("max_hours", DEFAULT_SESSION_HOURS)
    most = session.get("max_approvals", DEFAULT_SESSION_APPROVALS)
    hours = (_time_of(grant.data["valid_until"]) - _time_of(grant.data["created"])) / 3600
    if hours > longest or grant.data["max_approvals"] > most:
        problems.append(f"the grant {grant.id} exceeds the policy or the bounds of {longest} hours and {most} approvals")
    return problems


def _scope_problems(record: Entry, kind: str, session: dict, trusted_dir, default_head: str) -> list[str]:
    """Why the tasks or the plan of the record lie outside the policy, or the plan beyond its budget per plan (ADR-0022, b)."""
    problems = []
    tasks = session.get("tasks", "all")
    if kind in ("change", "states") and tasks != "all":
        named = [c.get("ref") for c in record.data["covers"] if c.get("kind") in ("change", "task")]
        problems += [f"the policy does not allow a session to decide on {task}" for task in named if task not in tasks]
    if kind == "plan":
        plan_id, plans = record.data["plan"], session.get("plans")
        if plans != "all" and plan_id not in (plans or []):
            problems.append(f"the policy does not allow a session to approve the plan {plan_id}")
        problem = _budget_problem(record, session.get("budget_per_plan_usd"), trusted_dir, default_head)
        if problem:
            problems.append(problem)
    return problems


def _budget_problem(approval: Entry, budget: Any, trusted_dir, default_head: str) -> str | None:
    """Why the plan the approval covers is not within the budget per plan, as its file at the head of the default branch records it."""
    plan_id = approval.data["plan"]
    if budget is None:
        return "the policy sets no budget per plan; a session approves no plan without one"
    path = f"plans/{plan_id}.yaml"
    try:
        plan, state = _yaml_at(Path(trusted_dir), default_head, path), _state_at(trusted_dir, default_head, [path])
    except RuleError as exc:
        return f"the plan {plan_id} cannot be read at the head of the default branch: {exc}"
    if [c.get("state") for c in approval.data["covers"] if c.get("kind") == "plan" and c.get("ref") == plan_id] != [state]:
        return f"the approval does not cover the plan {plan_id} as it is at the head of the default branch"
    cost = (plan.get("budget") or {}).get("cost_usd") if isinstance(plan, dict) else None
    if type(cost) not in (int, float):
        return f"the plan {plan_id} records no cost in its budget, so it cannot be held against the budget per plan"
    if cost > budget:
        return f"the plan {plan_id} has a budget of {cost} USD, more than the {budget} USD per plan the policy allows"
    return None


def _time_problems(record: Entry, grant: Entry, records: list[Entry], now: int, stands: bool) -> list[str]:
    """Why the record lies outside the time of the session, or on the branch after its first end record (ADR-0013, 4.4, as SR-047
    says it since RC-023). `stands`: `valid_until` is held against the time of the record only, not against `now`."""
    until = _time_of(grant.data["valid_until"])
    problems = []
    if record.time > until:
        problems.append(f"the {record.kind} was committed at {record.time}, after the session {grant.id} ended "
                        f"({grant.data['valid_until']})")
    if not stands and now >= until:
        problems.append(f"the session {grant.id} was valid until {grant.data['valid_until']}, which has passed")
    before = records[:records.index(record)]                # the order of the branch, never a time a record names
    ended = [r for r in before if r.kind == "session-end" and r.data.get("session") == grant.id]
    if ended:
        problems.append(f"the session {grant.id} ended with {ended[0].id}")
    return problems


def _time_of(stamp: str) -> int:
    return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))


def _policy(trusted_dir, default_head: str, allowed_signers: Path, approvers: tuple[str, ...]) -> tuple[str | None, dict | None]:
    """The signed policy at the head of the default branch: (problem, None) or (None, {hash, session}) (ADR-0013, point 1)."""
    try:
        content, signature = _show(trusted_dir, default_head, POLICY_PATH), _show(trusted_dir, default_head, POLICY_SIGNATURE_PATH)
    except RuleError as exc:
        return f"{exc}; no approval of a session counts without a signed policy", None
    try:
        data = yaml.safe_load(content.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        return f"{POLICY_PATH} is not valid YAML", None
    session = data.get("session") if isinstance(data, dict) else None
    if data.get("schema") != "factory/policy/1" or not isinstance(session, dict):
        return f"{POLICY_PATH} is not a policy of the form factory/policy/1", None
    if not _is_well_formed(session):
        return f"{POLICY_PATH} does not have the form factory/policy/1 asks for", None
    with tempfile.TemporaryDirectory(prefix="factory-policy-") as tmp:
        signature_file = Path(tmp) / "policy.sig"
        signature_file.write_bytes(signature)
        for approver in approvers:
            if role_of(approver) != ROLE_HUMAN:
                continue
            verified = subprocess.run([_program("ssh-keygen"), "-Y", "verify", "-f", str(allowed_signers), "-I", approver,
                                       "-n", POLICY_NAMESPACE, "-s", str(signature_file)], input=content, capture_output=True)
            if verified.returncode == 0:
                return None, {"hash": "sha256:" + hashlib.sha256(content).hexdigest(), "session": session}
    return f"the signature of {POLICY_PATH} verifies for no human approver of the frame in the namespace {POLICY_NAMESPACE}", None


def _is_well_formed(session: dict) -> bool:
    """Whether the part `session` of a policy has its form: with `projects` the one of ADR-0022, without it the one before.

    Either way at most twelve hours and fifty approvals; a field left out means four hours or ten approvals (RC-020).
    """
    widened = "projects" in session
    approves, tasks, plans, budget = (session.get(name) for name in ("approves", "tasks", "plans", "budget_per_plan_usd"))
    kinds = SESSION_KINDS + (SERVER_SESSION_KINDS if widened else ())

    def listed(value, pattern) -> bool:
        return value == "all" or (isinstance(value, list) and bool(value) and all(isinstance(v, str) and pattern.match(v) for v in value))

    return bool(isinstance(approves, list) and approves and all(a in kinds for a in approves)
                and (listed(tasks, _TASK) or (widened and tasks is None))
                and (plans is None or listed(plans, _PLAN))
                and (plans is not None or not {"plan-change", "plan", "plan-control"} & set(approves))
                and (not widened or listed(session["projects"], _PROJECT))
                and (budget is None or (widened and type(budget) in (int, float) and budget >= 0))
                and _is_bounded(session, "max_hours", LONGEST_SESSION_HOURS)
                and _is_bounded(session, "max_approvals", MOST_SESSION_APPROVALS))


def _is_bounded(session: dict, field: str, most: int) -> bool:
    """Whether the field is left out, or a whole number from 1 to `most` (FR-171, RC-020)."""
    return field not in session or (type(session[field]) is int and 1 <= session[field] <= most)


def _approval_problems(approval: Entry, by_id: dict[str, Entry], records_dir, head: str, default_head: str,
                       pull_request: int, repository: dict[str, Any], attempts: Attempts, gh,
                       stored_attestation: bool) -> tuple[list[str], str | None]:
    """Why this approval of the change does not let the head be merged; empty if it does. Also the evidence it names."""
    cover = approval.data["covers"][0]
    evidence = by_id.get(cover.get("evidence"))
    if evidence is None or evidence.kind != "evidence":
        return [f"the evidence {cover.get('evidence')} it names is not on the records branch"], None
    stated = evidence.data
    problems: list[str] = []

    # step 5: the evidence, and the test state a human approved before the start
    if stated["result"] != "passed":
        problems.append(f"the evidence {evidence.id} has the result '{stated['result']}', not 'passed'")
    if stated["implementation_commit"] != head:
        problems.append(f"the evidence {evidence.id} is for the commit {stated['implementation_commit']}, not for the head {head}")
    if stated["task"] != cover.get("ref"):
        problems.append(f"the evidence {evidence.id} is for {stated['task']}, the approval for {cover.get('ref')}")
    order = by_id.get(stated["work_order"])
    if order is None or order.kind != "workorder":
        return problems + [f"the work order {stated['work_order']} of the evidence is not on the records branch"], evidence.id
    start = order.data["starts_from"]
    if (order.data["run"], order.data["task"], order.data["base_commit"]) != (
            stated["agent_run"], stated["task"], stated["base_commit"]):
        problems.append(f"the evidence {evidence.id} does not name run, task and base commit of its work order {order.id}")
    approved = by_id.get(start["approval"])
    if approved is None or approved.kind != "approval" or approved.data["covers"][0].get("kind") == "change":
        return problems + [f"the approval of states {start['approval']} of the work order is not on the records branch"], evidence.id
    tests = [c for c in approved.data["covers"] if c.get("kind") == "tests" and c.get("ref") == stated["task"]]
    if len(tests) != 1:
        problems.append(f"the approval of states {approved.id} does not approve the tests of {stated['task']}")
    elif not (tests[0].get("state") == stated["test_state"] == start["states"]["tests"]):
        problems.append(f"the evidence {evidence.id} has the test state {stated['test_state']}; approved before the start "
                        f"was {tests[0].get('state')} ({approved.id})")

    # step 6: the result file and its attestation
    folder = evidence.path.rsplit("/", 1)[0]
    content = _show(records_dir, evidence.commit, f"{folder}/result.json")
    try:
        result = json.loads(content.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return problems + [f"the result file of the evidence {evidence.id} is not valid JSON"], evidence.id
    if not isinstance(result, dict) or result.get("schema") != "factory/result/1":
        return problems + [f"the result file of the evidence {evidence.id} is not a result of the verification"], evidence.id
    repo, repository_id = repository["full_name"], repository["id"]
    for name, found, expected, meaning in [
        ("result", result["result"], "passed", "what a merge needs"),
        ("result", result["result"], stated["result"], "the result of the evidence record"),
        ("implementation_commit", result["implementation_commit"], head, "the head of the pull request"),
        ("test_state", result["test_state"], stated["test_state"], "the test state of the evidence record"),
        ("definition_commit", result["definition_commit"], default_head,
         "the current head of the default branch; the default branch has moved since the verification"),
        ("definition_commit", result["definition_commit"], stated["base_commit"], "the base commit of the evidence record"),
        ("repository_id", result["repository_id"], repository_id, "the identifier of this repository"),
        ("pull_request", result["pull_request"], pull_request, "this pull request"),
        ("task", result["task"], stated["task"], "the task of the evidence record"),
        # a correction attempt of a task of a plan continues the branch of the first run (RC-015, proposed)
        ("run_ref", result["run_ref"], order.data.get("continues", {}).get("branch", f"x/x/{stated['agent_run']}").rsplit("/", 1)[1],
         "the run of the task branch of the evidence record"),
        ("run.id", str(result["run"]["id"]), str(stated["verification"]["run"]["id"]), "the verification run of the evidence record"),
    ]:
        if found != expected:
            problems.append(f"the result file names {name} = {found}, but {meaning} is {expected}")

    identity = signer_identity(repo, repository["default_branch"])
    run_uri = f"https://github.com/{repo}/actions/runs/{result['run']['id']}/attempts/{result['run']['attempt']}"
    with tempfile.TemporaryDirectory(prefix="factory-gate-") as tmp:
        file = Path(tmp) / "result.json"
        file.write_bytes(content)
        stored = {}
        if stored_attestation:
            for option, name in (("bundle", "bundle.jsonl"), ("trusted_root", "trusted_root.jsonl")):
                stored[option] = Path(tmp) / name
                stored[option].write_bytes(_show(records_dir, evidence.commit, f"{folder}/{name}"))
        try:
            attestations = gh.attestation_verify(file, repo, identity, **stored)
        except GitHubError as exc:
            attestations = None
            problems.append(f"the attestation of the result file did not verify: {exc}")
    if attestations is not None:
        mismatches = [certificate_problem(a, identity, repository_id, run_uri) for a in attestations]
        if not attestations or all(mismatches):
            problems.append("no attestation of the result file is from the verification run it names"
                            + (f": {mismatches[0]}" if mismatches else ""))

    # step 7: the rule on attempts, for every run of verify-trusted of this pull request and head
    if attempts.state == "none":
        problems.append(f"no run of verify-trusted is named for pull request {pull_request} and head {head}")
    elif attempts.state == "in progress":
        problems.append("a run of verify-trusted for this pull request and head is still in progress")
    else:
        failed = [f"run {r} attempt {a}: {c}" for r, a, c in attempts.attempts if c != "success"]
        if not attempts.passed:
            problems.append("an attempt of the verification failed; a later attempt that passed does not count "
                            f"({'; '.join(failed) or 'no completed attempt'})")
        if (attempts.run_id, attempts.attempt) != (result["run"]["id"], result["run"]["attempt"]):
            problems.append(f"the result file is of run {result['run']['id']} attempt {result['run']['attempt']}, but the latest "
                            f"attempt of the verification is run {attempts.run_id} attempt {attempts.attempt}")
    return problems, evidence.id


# ------------------------------------------------- owner changes (ADR-0009)

# The schemas of the artifacts an owner change may touch, as tools/make_schemas.py writes them to schemas/.
# This module imports nothing of the factory, so it carries them; a test fails if they differ from schemas/.
OWNER_SCHEMAS = {'frame': {'$schema': 'https://json-schema.org/draft/2020-12/schema',
           '$id': 'factory-frame-1.schema.json',
           'title': 'factory/frame/1',
           'type': 'object',
           'properties': {'schema': {'const': 'factory/frame/1'},
                          'project': {'type': 'string', 'pattern': '^[a-z0-9][a-z0-9-]*$'},
                          'owner': {'type': 'string', 'pattern': '^[^@\\s]+@role-human$'},
                          'approvers': {'type': 'array',
                                        'items': {'type': 'string', 'pattern': '^[^@\\s]+@role-human$'},
                                        'minItems': 1,
                                        'uniqueItems': True},
                          'confidentiality': {'enum': ['open', 'restricted', 'local only']},
                          'agent': {'type': 'string', 'pattern': '^[a-z0-9][a-z0-9-]*$'}},
           'required': ['schema', 'project', 'owner', 'approvers', 'confidentiality', 'agent'],
           'additionalProperties': False},
 'requirement': {'$schema': 'https://json-schema.org/draft/2020-12/schema',
                 '$id': 'factory-requirement-1.schema.json',
                 'title': 'factory/requirement/1',
                 'type': 'object',
                 'properties': {'schema': {'const': 'factory/requirement/1'},
                                'id': {'type': 'string', 'pattern': '^REQ-\\d{4}$'},
                                'statement': {'type': 'string', 'minLength': 1},
                                'acceptance_criteria': {'type': 'array',
                                                        'items': {'type': 'string', 'minLength': 1},
                                                        'minItems': 1}},
                 'required': ['schema', 'id', 'statement', 'acceptance_criteria'],
                 'additionalProperties': False},
 'task': {'$schema': 'https://json-schema.org/draft/2020-12/schema',
          '$id': 'factory-task-1.schema.json',
          'title': 'factory/task/1',
          'type': 'object',
          'properties': {'schema': {'const': 'factory/task/1'},
                         'id': {'type': 'string', 'pattern': '^TASK-\\d{4}$'},
                         'requirement': {'type': 'string', 'pattern': '^REQ-\\d{4}$'},
                         'acceptance_tests': {'type': 'array',
                                              'items': {'type': 'string',
                                                        'pattern': '^(?!/)(?!.*(^|/)\\.\\.(/|$))[^\\s].*$'},
                                              'minItems': 1,
                                              'uniqueItems': True},
                         'test_support': {'type': 'array',
                                          'items': {'type': 'string',
                                                    'pattern': '^(?!/)(?!.*(^|/)\\.\\.(/|$))[^\\s].*$'},
                                          'uniqueItems': True},
                         'allowed_paths': {'type': 'array',
                                           'items': {'type': 'string',
                                                     'pattern': '^(?!/)(?!.*(^|/)\\.\\.(/|$))[^\\s].*$'},
                                           'minItems': 1,
                                           'uniqueItems': True},
                         'instruction': {'type': 'string', 'minLength': 1},
                         'limits': {'type': 'object',
                                    'properties': {'time_minutes': {'type': 'integer', 'minimum': 1},
                                                   'turns': {'type': 'integer', 'minimum': 1},
                                                   'runs': {'type': 'integer', 'minimum': 1}},
                                    'required': ['time_minutes', 'turns', 'runs'],
                                    'additionalProperties': False},
                         'model': {'type': 'string', 'minLength': 1}},
          'required': ['schema',
                       'id',
                       'requirement',
                       'acceptance_tests',
                       'test_support',
                       'allowed_paths',
                       'instruction',
                       'limits',
                       'model'],
          'additionalProperties': False}}


def form_problem(schema: dict[str, Any], value: Any, where: str = "") -> str | None:
    """Why a value does not have the form a schema of OWNER_SCHEMAS asks for, or None.

    Knows exactly the keywords those schemas use: type, const, enum, pattern,
    minLength, minimum, properties, required, additionalProperties, items,
    minItems, uniqueItems. A schema with another keyword is an error of the
    factory, and is reported as one, never read as "anything goes".
    """
    known = {"$schema", "$id", "title", "type", "const", "enum", "pattern", "minLength", "minimum", "properties",
             "required", "additionalProperties", "items", "minItems", "uniqueItems"}
    name = where or "the document"
    if set(schema) - known:
        return f"{name}: the schema uses {sorted(set(schema) - known)}, which this check does not know"
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        return f"{name} must be {schema['const']!r}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{name} must be one of {schema['enum']}"
    kind = schema.get("type")
    fits = {"object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list),
            "string": lambda v: isinstance(v, str), "integer": lambda v: type(v) is int, None: lambda v: True}
    if kind not in fits:
        return f"{name}: the schema uses the type {kind!r}, which this check does not know"
    if not fits[kind](value):
        return f"{name} must be of type {kind}"
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            return f"{name} must not be empty"
        if "pattern" in schema and not re.search(schema["pattern"], value):
            return f"{name} does not have the form {schema['pattern']}"
    if type(value) is int and "minimum" in schema and value < schema["minimum"]:
        return f"{name} must be at least {schema['minimum']}"
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            return f"{name} must have at least {schema['minItems']} entries"
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            return f"{name} names an entry twice"
        for index, item in enumerate(value):
            problem = form_problem(schema.get("items", {}), item, f"{name}[{index}]")
            if problem:
                return problem
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                return f"{name} has no field {key!r}"
        for key, item in value.items():
            if not isinstance(key, str) or key not in properties:
                if schema.get("additionalProperties", True) is False:
                    return f"{name} has the field {key!r}, which the format does not know"
                continue
            problem = form_problem(properties[key], item, f"{where}.{key}" if where else key)
            if problem:
                return problem
    return None


def signer_lines(text: bytes) -> list[tuple[str, dict[str, str], str, str]]:
    """The lines of a list of signers: (principal, options, key type, key). The list must pass `parse_signers`."""
    parse_signers(text)
    lines = []
    for line in text.decode("utf-8").splitlines():
        tokens = line.split()
        if not tokens or tokens[0].startswith("#"):
            continue
        at = next(i for i, t in enumerate(tokens) if i >= 1 and _KEY_TYPE.match(t))
        options = dict(option.split("=", 1) for option in ",".join(tokens[1:at]).split(",") if option)
        lines.append((tokens[0], {k: v.strip('"') for k, v in options.items()}, tokens[at], tokens[at + 1]))
    return lines


def _moment(stamp: str) -> int:
    return calendar.timegm(time.strptime(stamp, "%Y%m%d%H%M%SZ"))


def keys_valid_now(text: bytes, principal: str, now: int) -> list[tuple[str, str]]:
    """(key type, key) of every key the list names for the principal and that is valid at the time `now`.

    A key with `valid-before` counts only before that time, one with
    `valid-after` only from that time on. The time of a commit plays no part.
    """
    valid = []
    for name, options, key_type, key in signer_lines(text):
        if name != principal:
            continue
        if "valid-before" in options and now >= _moment(options["valid-before"]):
            continue
        if "valid-after" in options and now < _moment(options["valid-after"]):
            continue
        valid.append((key_type, key))
    return valid


def _yaml_at(repo: Path, commit: str, path: str) -> Any:
    try:
        return yaml.safe_load(_show(repo, commit, path).decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        raise RuleError(f"{path} at {commit} is not valid YAML") from None


def check_owner_change(repo_dir: Path | str, base: str, head: str, now: int | None = None, *,
                       records_dir: Path | str | None = None, records_ref: str = "HEAD", project: str | None = None) -> list[str]:
    """Why the commits from `base` to `head` are not an owner change that may be merged; empty if they are.

    ADR-0009, decision points 2 and 3. `repo_dir` holds both commits; `base`
    is the head of the default branch, which the caller takes from a trusted
    source. Everything that is trusted is read at `base`: the frame, which
    names the owner's principal, and the list of signers. Nothing of `head`
    is run; its files are read as data.

    Point 2: `head` descends from `base`; every commit in between has one
    parent and a good signature of a key that the list of signers at `base`
    names for the owner's principal and that is valid at the time `now` of
    this check, whatever time the commit claims.

    Point 2 as added to by ADR-0022, decision 1: with `records_dir`, a
    repository that holds the records branch at `records_ref`, a commit may
    instead carry a good signature of the session key of a grant on that
    branch. It counts only if the policy at `base` lists `states` and
    `project` (owner/name), the grant is within it, the commit was made while
    the grant was valid, the grant is still valid and has no end record; and
    the change must then only add the files of a draft (DRAFT_FOLDERS).

    Point 3: the change touches neither `.github/` nor a folder of the files
    the factory ships; it adds and changes regular files only; after it, the
    frame fits its schema and names the same owner, the list of signers can
    be read and holds a key of the owner that is valid now, and every
    requirement and task it adds or changes fits its schema.
    """
    repo = _absolute(repo_dir)
    now = int(time.time()) if now is None else now
    for name, commit in (("base", base), ("head", head)):
        if not _COMMIT.fullmatch(commit or "") or _git(repo, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
            return [f"the {name} {commit!r} is not a commit of this repository"]
    if base == head or _git(repo, "merge-base", "--is-ancestor", base, head).returncode != 0:
        return [f"the head {head} does not lie on top of the head {base} of the default branch; "
                "an owner branch must be up to date and hold at least one commit"]
    try:
        frame = _yaml_at(repo, base, FRAME_PATH)
        owner = frame.get("owner") if isinstance(frame, dict) else None
        if not isinstance(owner, str) or form_problem(OWNER_SCHEMAS["frame"]["properties"]["owner"], owner, "owner"):
            return [f"{FRAME_PATH} of the default branch names no owner"]
        signers = _show(repo, base, SIGNERS_PATH)
        try:
            valid = keys_valid_now(signers, owner, now)
        except ValueError as exc:
            return [f"the list of signers of the default branch: {exc}"]
        if not valid:
            return [f"the list of signers of the default branch holds no key of {owner} that is valid at the time of "
                    f"this check ({now}); a retired key cannot authorise an owner change"]
        sessions, unreadable = {}, None
        if records_dir is not None:
            approvers = tuple(frame.get("approvers") or ())
            sessions, unreadable = _draft_sessions(repo, base, signers, approvers, records_dir, records_ref, project, now)
        problems, by_session = _signature_problems(repo, base, head, owner, valid, sessions)
        if problems and unreadable:
            problems.append(unreadable)
        for commit, principal in by_session:
            problems += _draft_commit_problems(repo, commit, *sessions[principal])
        if by_session:
            problems += _draft_shape_problems(repo, base, head)
        problems += _content_problems(repo, base, head, owner, now)
    except RuleError as exc:
        return [str(exc)]
    return problems


def _signature_problems(repo: Path, base: str, head: str, owner: str, valid: list[tuple[str, str]],
                        sessions: dict[str, tuple[Entry, list[str]]]) -> tuple[list[str], list[tuple[str, str]]]:
    """Why a commit is not signed by the owner or a session; and the commits a session signed, with its principal."""
    listed = _git(repo, "rev-list", "--parents", f"{base}..{head}")
    if listed.returncode != 0 or not listed.stdout.strip():
        raise RuleError(f"the commits from {base} to {head} cannot be listed")
    problems, by_session = [], []
    with tempfile.TemporaryDirectory(prefix="factory-owner-") as tmp:
        # Only the keys of the owner that are valid now, without their time limits: the signature of a commit
        # is then judged at the time of this check, not at the time the commit claims (decision point 2).
        # And the key of each grant of the records branch, if the caller gave it (ADR-0022, decision 1).
        file = Path(tmp) / "allowed_signers"
        file.write_bytes("".join(f'{owner} namespaces="git" {key_type} {key}\n' for key_type, key in valid).encode("utf-8")
                         + b"".join(session_signer_line(grant) for grant, _ in sessions.values()))
        for line in _text(listed.stdout).splitlines():
            commit, *parents = line.split()
            if len(parents) != 1:
                problems.append(f"the commit {commit} has {len(parents)} parents; an owner branch holds no merge commit")
                continue
            verified = _git(repo, "-c", "gpg.format=ssh", "-c", f"gpg.ssh.allowedSignersFile={file}",
                            "-c", "gpg.minTrustLevel=fully", "verify-commit", commit)
            output = _text(verified.stderr + b"\n" + verified.stdout)
            match = _GOOD_SIGNATURE.search(output)
            if verified.returncode == 0 and match and match.group(1) in sessions:
                by_session.append((commit, match.group(1)))
            elif verified.returncode != 0 or not match or match.group(1) != owner:
                problems.append(f"the commit {commit} has no good signature of a key of {owner} that is valid now: "
                                f"{output.splitlines()[0] if output else 'the commit is not signed'}")
    return problems, by_session


def _draft_sessions(repo: Path, base: str, signers: bytes, approvers: tuple[str, ...], records_dir: Path | str, records_ref: str,
                    project: str | None, now: int) -> tuple[dict[str, tuple[Entry, list[str]]], str | None]:
    """Each grant of the records branch by its principal, with why it does not let its session sign the owner commit of a
    draft now (ADR-0022, decision 1); or no grant and why the records branch cannot be read."""
    with tempfile.TemporaryDirectory(prefix="factory-owner-") as tmp:
        signers_file = Path(tmp) / "allowed_signers"
        signers_file.write_bytes(signers)
        try:
            records = read_records(records_dir, records_ref, signers_file, approvers, now)
        except RuleError as exc:
            return {}, f"the records branch cannot be read, so no commit signed in a session can count: {exc}"
        problem, policy = _policy(repo, base, signers_file, approvers)
    sessions = {}
    for grant in (r for r in records if r.kind == "grant"):
        problems = [problem] if problem else _grant_problems("states", grant, policy, project, grant.data["policy"])
        if now >= _time_of(grant.data["valid_until"]):
            problems.append(f"the session {grant.id} was valid until {grant.data['valid_until']}, which has passed")
        problems += [f"the session {grant.id} ended with {r.id}" for r in records
                     if r.kind == "session-end" and r.data.get("session") == grant.id][:1]
        sessions[f"{grant.id}@role-session"] = (grant, problems)
    return sessions, None


def _draft_commit_problems(repo: Path, commit: str, grant: Entry, problems: list[str]) -> list[str]:
    """Why a commit signed in the session of `grant` does not count, with the problems of the grant itself."""
    made = int(_text(_git(repo, "log", "-1", "--format=%ct", commit).stdout))
    if not grant.time <= made <= _time_of(grant.data["valid_until"]):
        problems = problems + [f"it was made at {made}, outside the time of the grant ({grant.time} to {grant.data['valid_until']})"]
    return [f"the commit {commit} is signed in the session {grant.id} and does not count: {problem}" for problem in problems]


def _draft_shape_problems(repo: Path, base: str, head: str) -> list[str]:
    """Why a change signed in a session is not the owner commit of a draft: it may only add files under DRAFT_FOLDERS."""
    raw = _git(repo, "diff-tree", "--no-renames", "-r", "-z", "--name-status", base, head)
    if raw.returncode != 0:
        raise RuleError(f"the changes from {base} to {head} cannot be read: {_text(raw.stderr)}")
    fields = raw.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    return [f"the change {'adds' if status == 'A' else 'changes or removes'} {path}; a change signed in a session may only add "
            f"the files of a draft, under {', '.join(DRAFT_FOLDERS)}"
            for status, path in zip(fields[0::2], fields[1::2]) if status != "A" or not path.startswith(DRAFT_FOLDERS)]


def _content_problems(repo: Path, base: str, head: str, owner: str, now: int) -> list[str]:
    raw = _git(repo, "diff-tree", "--no-renames", "-r", "-z", base, head)
    if raw.returncode != 0:
        raise RuleError(f"the changes from {base} to {head} cannot be read: {_text(raw.stderr)}")
    fields = raw.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    problems, changed = [], []
    for meta, path in zip(fields[0::2], fields[1::2]):
        _, new_mode, _, _, status = meta.lstrip(":").split(" ")
        if any(path.startswith(prefix) for prefix in OWNER_MAY_NOT_TOUCH):
            problems.append(f"the change touches {path}; an owner change may touch neither .github/ nor a file the factory ships")
        elif status != "D":
            if new_mode != _FILE_MODE:
                problems.append(f"the change leaves {path} with mode {new_mode}; only regular files ({_FILE_MODE}) are allowed")
            changed.append(path)
    if not fields[0]:
        problems.append("the change changes no file")

    frame = _yaml_at(repo, head, FRAME_PATH) if _git(repo, "cat-file", "-e", f"{head}:{FRAME_PATH}").returncode == 0 else None
    form = form_problem(OWNER_SCHEMAS["frame"], frame) if frame is not None else "it does not exist"
    if form:
        problems.append(f"after the change, {FRAME_PATH} does not fit its format: {form}")
    elif frame["owner"] != owner:
        problems.append(f"the change names {frame['owner']} as owner in the frame; the owner of the project is {owner}")
    try:
        if not keys_valid_now(_show(repo, head, SIGNERS_PATH), owner, now):
            problems.append(f"after the change, the list of signers holds no valid key of {owner}")
    except (RuleError, ValueError) as exc:
        problems.append(f"after the change, the list of signers cannot be read: {exc}")
    for path in changed:
        match = _ARTIFACT.fullmatch(path)
        if not match:
            continue
        kind = "requirement" if match.group(1) == "requirements" else "task"
        try:
            data = _yaml_at(repo, head, path)
        except RuleError as exc:
            problems.append(str(exc))
            continue
        form = form_problem(OWNER_SCHEMAS[kind], data)
        if form:
            problems.append(f"{path} does not fit the format of a {kind}: {form}")
        elif data["id"] != match.group(2):
            problems.append(f"{path} holds the identifier {data['id']}, which does not fit its name")
    return problems


def owner_result(problems: list[str], scan_outcome: str, *, repository_id: int, run_id: int, attempt: int,
                 pull_request: int, base: str, head: str) -> dict[str, Any]:
    """The result file `verify-trusted` writes for an owner branch (decision point 4).

    `passed` only if the checks of points 2 and 3 found nothing and the secret
    scanner found nothing. No acceptance test is run for an owner change.
    """
    if problems or scan_outcome == "failure":
        result = "failed"
    else:
        result = "passed" if scan_outcome == "success" else "not executable"
    return {"schema": OWNER_RESULT, "kind": "owner_change", "repository_id": repository_id,
            "run": {"id": run_id, "attempt": attempt}, "pull_request": pull_request,
            "base_commit": base, "head_commit": head, "definition_commit": base, "result": result,
            "problems": list(problems) + (["the secret scanner found something in the commits"] if scan_outcome == "failure" else [])}


def check_owner_merge(candidate_dir: Path | str, trusted_dir: Path | str, head: str, gh, *, pull_request: int,
                      trusted_ref: str = "HEAD", now: int | None = None, wait_seconds: int = 0,
                      sleep=time.sleep, records_dir: Path | str | None = None) -> Decision:
    """Whether the head of an owner branch may be merged (ADR-0009, decision point 5).

    `trusted_dir` holds the default branch at `trusted_ref`; `candidate_dir`
    is a repository that holds the commits of the pull request, which are
    read and never run. Passes only if the checks of points 2 and 3 hold,
    made here again, and `verify-trusted` wrote an attested result of the
    kind `owner_change` that passed for exactly this base and this head.

    `gh` answers what `check_merge` asks and `result_file(run)`. With
    `wait_seconds`, the check waits that long for a run of `verify-trusted`
    that has not ended: both jobs start with the same event. With
    `records_dir`, the owner commit of a draft may be signed in a session
    (ADR-0022, decision 1), for the project `gh` names.
    """
    if not _COMMIT.fullmatch(head or ""):
        return Decision(False, (f"{head!r} is not a commit identifier",))
    resolved = _git(_absolute(trusted_dir), "rev-parse", "--verify", "--quiet", f"{trusted_ref}^{{commit}}")
    if resolved.returncode != 0:
        return Decision(False, (f"the default branch cannot be read at {trusted_ref}",))
    base = _text(resolved.stdout)
    try:
        project = gh.repository()["full_name"] if records_dir is not None else None
    except GitHubError as exc:
        return Decision(False, (f"GitHub could not be asked: {exc}",))
    problems = check_owner_change(candidate_dir, base, head, now, records_dir=records_dir, project=project)
    if problems:
        return Decision(False, tuple(problems))
    try:
        version = tuple(gh.gh_version())
        if version < GH_MINIMUM:
            return Decision(False, (f"gh {'.'.join(map(str, version))} is older than "
                                    f"{'.'.join(map(str, GH_MINIMUM))}; attestations are not verified with it",))
        repository = gh.repository()
        attempts = attempts_of(gh, pull_request, head)
        waited = 0
        while attempts.state != "completed" and waited < wait_seconds:
            sleep(10)
            waited += 10
            attempts = attempts_of(gh, pull_request, head)
        if attempts.state == "none":
            return Decision(False, (f"no run of verify-trusted is named for pull request {pull_request} and head {head}",))
        if attempts.state == "in progress":
            return Decision(False, ("a run of verify-trusted for this pull request and head is still in progress",))
        if not attempts.passed:
            failed = [f"run {r} attempt {a}: {c}" for r, a, c in attempts.attempts if c != "success"]
            return Decision(False, ("an attempt of the verification failed; a later attempt that passed does not count "
                                    f"({'; '.join(failed) or 'no completed attempt'})",))
        content = gh.result_file(attempts.run_id)
    except GitHubError as exc:
        return Decision(False, (f"GitHub could not be asked: {exc}",))
    if content is None:
        return Decision(False, (f"the run {attempts.run_id} of verify-trusted left no result file",))
    try:
        result = json.loads(content.decode("utf-8"))
        run = result["run"]
        found = {"schema": result["schema"], "kind": result["kind"], "result": result["result"],
                 "base_commit": result["base_commit"], "definition_commit": result["definition_commit"],
                 "head_commit": result["head_commit"], "repository_id": result["repository_id"],
                 "pull_request": result["pull_request"], "run": (run["id"], run["attempt"])}
    except (ValueError, UnicodeDecodeError, KeyError, TypeError):
        return Decision(False, ("the result file of verify-trusted is not the result of an owner change",))
    expected = {"schema": OWNER_RESULT, "kind": "owner_change", "result": "passed", "base_commit": base,
                "definition_commit": base, "head_commit": head, "repository_id": repository["id"],
                "pull_request": pull_request, "run": (attempts.run_id, attempts.attempt)}
    reasons = [f"the result file names {name} = {found[name]}, expected {value}"
               for name, value in expected.items() if found[name] != value]
    identity = signer_identity(repository["full_name"], repository["default_branch"])
    run_uri = f"https://github.com/{repository['full_name']}/actions/runs/{attempts.run_id}/attempts/{attempts.attempt}"
    with tempfile.TemporaryDirectory(prefix="factory-gate-") as tmp:
        file = Path(tmp) / "result.json"
        file.write_bytes(content)
        try:
            attestations = gh.attestation_verify(file, repository["full_name"], identity)
        except GitHubError as exc:
            return Decision(False, tuple(reasons + [f"the attestation of the result file did not verify: {exc}"]))
    mismatches = [certificate_problem(a, identity, repository["id"], run_uri) for a in attestations]
    if not attestations or all(mismatches):
        reasons.append("no attestation of the result file is from the verification run it names"
                       + (f": {mismatches[0]}" if mismatches else ""))
    return Decision(not reasons, tuple(reasons))


# -------------------------------------------------------- the gate as a job

class GhCommand:
    """What the rule asks of GitHub, through `gh`, for the job `approval-gate`.

    The repository is taken from the environment of the job, not from an
    answer of the API. The token of the job is read by `gh` from `GH_TOKEN`;
    nothing here holds or prints it.
    """

    def __init__(self, repo: str, repository_id: int, default_branch: str, executable: str = "gh") -> None:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise ValueError(f"{repo!r} is not a repository of the form owner/name")
        self.repo, self.repository_id, self.default_branch, self.executable = repo, repository_id, default_branch, executable

    def _run(self, *args: str, binary: bool = False) -> Any:
        try:
            result = subprocess.run([_program(self.executable), *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitHubError(f"gh {args[0]} could not be run: {type(exc).__name__}") from None
        if result.returncode != 0:
            raise GitHubError(f"gh {' '.join(args[:2])} failed: {_text(result.stderr)}")
        return result.stdout if binary else result.stdout.decode("utf-8", errors="replace")

    def repository(self) -> dict[str, Any]:
        return {"id": self.repository_id, "full_name": self.repo, "default_branch": self.default_branch}

    def gh_version(self) -> tuple[int, ...]:
        match = re.search(r"gh version (\d+)\.(\d+)\.(\d+)", self._run("--version"))
        if not match:
            raise GitHubError("gh does not report its version")
        return tuple(int(part) for part in match.groups())

    def workflow_runs(self, workflow: str) -> list[dict[str, Any]]:
        pages = json.loads(self._run(
            "api", "--paginate", "--slurp", "--method", "GET", "-H", "Accept: application/vnd.github+json",
            f"repos/{self.repo}/actions/workflows/{workflow}/runs", "-f", "event=pull_request_target", "-F", "per_page=100"))
        return [run for page in pages for run in page.get("workflow_runs", [])]

    def run_attempt(self, run_id: int, attempt: int) -> dict[str, Any]:
        return json.loads(self._run("api", "-H", "Accept: application/vnd.github+json",
                                    f"repos/{self.repo}/actions/runs/{int(run_id)}/attempts/{int(attempt)}"))

    def pull_request_files(self, pull_request: int) -> list[str]:
        """The paths a pull request changes, a renamed file under both of its names (SR-052, proposed)."""
        pages = json.loads(self._run("api", "--paginate", "--slurp", "--method", "GET", "-H", "Accept: application/vnd.github+json",
                                     f"repos/{self.repo}/pulls/{int(pull_request)}/files", "-F", "per_page=100"))
        files = [entry for page in pages for entry in page]
        return sorted({name for entry in files for name in (entry.get("filename"), entry.get("previous_filename")) if name})

    def result_file(self, run_id: int) -> bytes | None:
        """`result.json` of the artifact `result` of a run of `verify-trusted`, or None if the run left none."""
        # With -f or -F and no method, `gh api` sends POST, and GitHub answers 404 (finding of OC-01, 29 Nov 2026).
        listed = json.loads(self._run("api", "--method", "GET", "-H", "Accept: application/vnd.github+json",
                                      f"repos/{self.repo}/actions/runs/{int(run_id)}/artifacts", "-F", "per_page=100"))
        named = [a for a in listed.get("artifacts", []) if a.get("name") == "result" and not a.get("expired")]
        if not named:
            return None
        archive = self._run("api", f"repos/{self.repo}/actions/artifacts/{int(named[-1]['id'])}/zip", binary=True)
        try:
            with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
                info = zipped.getinfo("result.json")
                if info.file_size > 1024 * 1024:
                    raise GitHubError("the result file of the run is larger than a result can be")
                return zipped.read(info)
        except (zipfile.BadZipFile, KeyError):
            return None

    def attestation_verify(self, file: Path, repo: str, cert_identity: str, *, bundle: Path | None = None,
                           trusted_root: Path | None = None) -> list[dict[str, Any]]:
        args = ["attestation", "verify", str(file), "--repo", repo, "--cert-identity", cert_identity,
                "--deny-self-hosted-runners", "--format", "json"]
        if bundle is not None:
            args += ["--bundle", str(bundle)]
        if trusted_root is not None:
            args += ["--custom-trusted-root", str(trusted_root)]
        verified = json.loads(self._run(*args))
        if not isinstance(verified, list) or not verified:
            raise GitHubError("gh attestation verify returned no verified attestation")
        return verified


def _owner_verify(args, env) -> int:
    """`verify-trusted` for an owner branch: write the result file. Exit code 0 if it could be written."""
    trusted, candidate = _absolute(args.trusted), _absolute(args.candidate)
    try:
        head, base = env["HEAD_SHA"], env["DEFINITION_SHA"]
        numbers = {name: int(env[key]) for name, key in (("repository_id", "REPOSITORY_ID"), ("run_id", "RUN_ID"),
                                                          ("attempt", "RUN_ATTEMPT"), ("pull_request", "PULL_REQUEST"))}
    except (KeyError, ValueError) as exc:
        print(f"verify-trusted: the job does not say what to check ({type(exc).__name__}: {exc})")
        return 1
    if not OWNER_BRANCH.fullmatch(env.get("HEAD_REF", "")):
        print("verify-trusted: the head branch is not an owner branch")
        return 1
    at = _git(trusted, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if at.returncode != 0 or _text(at.stdout) != base:
        problems = [f"the trusted checkout is not at the commit {base} of this run"]
    else:
        # The records branch lets the owner commit of a draft count with a session key (ADR-0022, decision 1);
        # without a checkout of it, such a commit fails here.
        problems = check_owner_change(candidate, base, head, records_dir=_absolute(args.records), project=env.get("GITHUB_REPOSITORY"))
    result = owner_result(problems, env.get("SCAN_OUTCOME", ""), base=base, head=head, **numbers)
    Path(args.owner_verify).write_bytes((json.dumps(result, indent=2) + "\n").encode("utf-8"))
    if env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
            handle.write(f"result={result['result']}\n")
    print(f"verify-trusted: owner change from {base} to {head}: {result['result']}")
    for problem in result["problems"]:
        print(f"  - {problem}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """The job `approval-gate`: exit code 0 only if the head of the pull request may be merged.

    With `--owner-verify FILE` it is the step of `verify-trusted` that judges
    an owner branch and writes its result file (ADR-0009).
    """
    env = os.environ
    parser = argparse.ArgumentParser(description="The rule for a merge of the AI Software Factory, as the job approval-gate.")
    parser.add_argument("--records", default="records", help="checkout of the records branch, with its whole history")
    parser.add_argument("--trusted", default="trusted", help="checkout of the default branch")
    parser.add_argument("--candidate", default="candidate", help="for an owner branch: checkout of the head, read and never run")
    parser.add_argument("--owner-verify", metavar="FILE", help="write the result of verify-trusted for an owner branch")
    parser.add_argument("--gh", default="gh", help="the command line of GitHub, in the pinned version")
    args = parser.parse_args(argv)
    if args.owner_verify:
        return _owner_verify(args, env)
    records, trusted = _absolute(args.records), _absolute(args.trusted)
    # A path to gh is made absolute; a bare name stays a name, looked for on PATH (`_program`).
    executable = str(_absolute(args.gh)) if os.path.dirname(args.gh) else args.gh
    try:
        head, number = env["HEAD_SHA"], int(env["PULL_REQUEST"])
        gh = GhCommand(env["GITHUB_REPOSITORY"], int(env["GITHUB_REPOSITORY_ID"]), env["DEFAULT_BRANCH"], executable)
    except (KeyError, ValueError) as exc:
        print(f"approval-gate: the job does not say what to check ({type(exc).__name__}: {exc})")
        return 1
    if OWNER_BRANCH.fullmatch(env.get("HEAD_REF", "")):
        # The name grants nothing: it only chooses the rule. The rule asks for the owner's signatures.
        decision = check_owner_merge(args.candidate, trusted, head, gh, pull_request=number, wait_seconds=OWNER_WAIT,
                                     records_dir=records)
        if decision.passed:
            print(f"approval-gate: passed for pull request {number}, head {head}: an owner change, "
                  "every commit signed by the owner, verified by verify-trusted")
            return 0
    else:
        decision = check_merge(records, trusted, head, trusted / ".factory" / "allowed_signers", gh, pull_request=number)
        if decision.passed:
            print(f"approval-gate: passed for pull request {number}, head {head}: "
                  f"approval {decision.approval}, evidence {decision.evidence}")
            return 0
    print(f"approval-gate: refused for pull request {number}, head {head}")
    for reason in decision.reasons:
        print(f"  - {reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
