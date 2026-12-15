#!/usr/bin/env python3
"""Steps of the drafting job of the AI Software Factory (factory-draft.yml; RC-013, ADR-0016, option A).

Shipped file of the project; protected content. The job drafts a task from
an intent of the human, in two phases: `questions`, then `draft`. It reads the
default branch at one commit (the trusted checkout) and the branch of the
draft at one commit, and nothing else: no records branch, no task branch, no
diff, trace or run of any task. The agent gets the intent, the answers of the
human and the reasons of rejected drafts as its instruction, after a rejection
also the rejected draft as its starting point, has file tools only, and what it
writes reaches the draft branch only as a patch the core applies. The helpers of the agent job are reused: both scripts lie in the
same folder of the trusted checkout.

    check    the draft checkout is the trusted commit plus the intent folder, in signed commits
    package  the patch of the allowed paths of the phase, scanned for secrets; a draft whose YAML or JSON does
             not parse, or whose requirement or task does not fit its form, makes no package and names the reason
    report   numbers and names of what happened, never the content of the model
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gate"))
import agent_job  # noqa: E402  (the shipped script beside this one)
import approval_gate  # noqa: E402  (the shipped gate script: the forms of the requirement and the task, one implementation)
from agent_job import GOOD_SIGNATURE, MODEL, Refused, agent_state, env, number, output, read_json, write_json  # noqa: E402

REPORT_SCHEMA = "factory/draft-report/1"
TASK = re.compile(r"TASK-\d{4}")
REQUIREMENT = re.compile(r"REQ-\d{4}")
PLAN = re.compile(r"PLN-\d{8}T\d{6}Z-[0-9a-f]{6}")
MAX_ATTEMPTS = 3                                    # correction attempts a plan may allow at most (ADR-0019, decision 3)
COMMIT = re.compile(r"[0-9a-f]{40}")
PHASES = ("questions", "draft")
MAX_QUESTIONS = 7
INTENTS = ".factory/intents"
REJECTION = re.compile(r"^## Rejected (\d+) \(\S+, draft ([0-9a-f]{40})\)\n\n(.*?)(?=^## Rejected |\Z)", re.M | re.S)


def checked_inputs() -> dict[str, Any]:
    """The inputs of the workflow and the commit it was dispatched on, each in its form."""
    values = {"task": (env("TASK"), TASK), "requirement": (env("REQUIREMENT"), REQUIREMENT), "model": (env("MODEL"), MODEL),
              "plan": (env("PLAN"), PLAN), "draft_commit": (env("DRAFT_COMMIT"), COMMIT), "base_commit": (env("BASE_COMMIT"), COMMIT)}
    inputs: dict[str, Any] = {}
    for name, (value, form) in values.items():
        if not form.fullmatch(value):
            raise Refused(f"the input {name} does not have the form the factory accepts")
        inputs[name] = value
    if env("PHASE") not in PHASES:
        raise Refused("the input phase is neither questions nor draft")
    inputs["phase"] = env("PHASE")
    turns, agent, job = (number(env(name), f"the input {name.lower()}") for name in ("TURNS", "AGENT_MINUTES", "JOB_MINUTES"))
    if job > agent_job.JOB_MINUTES_CEILING or job < agent:
        raise Refused("the input job_minutes is above the ceiling or smaller than agent_minutes")
    inputs.update(turns=turns, agent_minutes=agent, job_minutes=job)
    return inputs


def allowed_paths(inputs: dict[str, Any]) -> list[str]:
    """What the patch of the phase may hold; the core cuts it to the same paths again."""
    folder = f"{INTENTS}/{inputs['task']}"
    if inputs["phase"] == "questions":
        return [f"{folder}/questions.md"]
    # A draft may add further requirements and tasks when it is a plan (RC-015, proposed); the checks refuse a
    # change to one that exists, and a plan file other than the one the core reserved.
    return ["requirements", "tasks", "tests/acceptance", f"plans/{inputs['plan']}.yaml", f"{folder}/notes.md"]


# ----------------------------------------------------------------------- check

def _git(folder: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(folder), *args], env=dict(os.environ, LC_ALL="C", TZ="UTC"),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def check_draft_checkout(project: Path, inputs: dict[str, Any], signers: Path) -> list[str]:
    """The commits of the draft branch from the base to its head: each signed with the recording key, together
    changing the intent folder only. Returns the files of the folder at the head."""
    base, head, task = inputs["base_commit"], inputs["draft_commit"], inputs["task"]
    folder = f"{INTENTS}/{task}"
    if _git(project, "rev-parse", "HEAD").stdout.decode().strip() != head:
        raise Refused("the draft checkout is not at the draft commit")
    if _git(project, "merge-base", "--is-ancestor", base, head).returncode != 0:
        raise Refused(f"the draft commit {head} does not descend from the trusted commit {base}; the draft needs a new intent")
    listed = _git(project, "rev-list", f"{base}..{head}")
    commits = listed.stdout.decode("ascii", errors="replace").split()
    if listed.returncode != 0 or not commits:
        raise Refused("the commits of the draft branch cannot be listed")
    if not signers.is_file():
        raise Refused("the list of signers of the default branch cannot be read")
    for commit in commits:
        verified = _git(project, "-c", "gpg.format=ssh", "-c", f"gpg.ssh.allowedSignersFile={signers.resolve()}",
                        "-c", "gpg.minTrustLevel=fully", "verify-commit", commit)
        match = GOOD_SIGNATURE.search((verified.stderr + b"\n" + verified.stdout).decode("utf-8", errors="replace"))
        if verified.returncode != 0 or not match or not match.group(1).endswith("@role-factory"):
            raise Refused(f"the commit {commit} of the draft branch has no good signature of the recording key")
    changed = _git(project, "diff", "--name-only", "--no-renames", base, head).stdout.decode("utf-8", errors="replace").split("\n")
    outside = [path for path in changed if path and not path.startswith(folder + "/")]
    if outside:
        raise Refused(f"the draft branch changes {outside[0]}, which is outside {folder}/")
    files = sorted(path for path in changed if path)
    if f"{folder}/intent.md" not in files:
        raise Refused(f"{folder}/intent.md is not on the draft branch")
    header = dict(re.findall(r"^(base|requirement): (\S+)$", (project / folder / "intent.md").read_text(encoding="utf-8"), re.M))
    if header.get("base") != base or header.get("requirement") != inputs["requirement"]:
        raise Refused("the header of intent.md does not name the trusted commit and the requirement of this job")
    return files


FORMS = """\
Form of requirements/REQ-NNNN.yaml (schema factory/requirement/1):
    schema: factory/requirement/1
    id: REQ-NNNN
    statement: One sentence that says what the software must do.
    acceptance_criteria:
      - One criterion that a test can decide.
      - "Assumption: a criterion that rests on an unanswered question says so, like this."

Form of tasks/TASK-NNNN.yaml (schema factory/task/1); every field is required:
    schema: factory/task/1
    id: TASK-NNNN
    requirement: REQ-NNNN
    acceptance_tests: [tests/acceptance/test_<topic>.py]
    test_support: []                     # every other file under tests/acceptance/ the tests use; may be empty
    allowed_paths: [src/<package>/]      # where the coding agent may write; never requirements/, tasks/, tests/acceptance/, .factory/, .github/
    instruction: What the coding agent is to build so that the acceptance tests pass.
    limits: {time_minutes: 20, turns: 30, runs: 3}
    model: <the model named in the instruction>

Form of plans/PLN-….yaml (schema factory/plan/1), only when the intent needs more than one task:
    schema: factory/plan/1
    id: <the plan identifier named in the instruction>
    intent: TASK-NNNN                    # the task of the intent, the first task of the plan
    goal: One sentence that says what the plan achieves for the human.
    tasks:                               # in the order they run; each one reviewable change
      - {id: TASK-NNNN, purpose: What this task changes and why.}
      - {id: TASK-NNNN, purpose: What this task changes and why., after: [TASK-NNNN]}   # after: tasks it needs merged first
    attempts: {max: 3}                   # correction attempts per task after a failed verification, 0 to 3
    budget: {minutes: 1, cost_usd: null, basis: filled in by the core}   # leave as it is: the core derives the budget
"""


def rejected_draft(project: Path, inputs: dict[str, Any], notes: str) -> tuple[int, str, dict[str, str]] | None:
    """The last rejected draft: its number, the reason of the human and its files, read at the commit rejected.md names
    (a commit of the branch, signed with the recording key, as the check saw). None if no draft was rejected."""
    found = REJECTION.findall(notes)
    if not found:
        return None
    number, commit, reason = found[-1]
    changed = _git(project, "diff", "--name-only", "--no-renames", inputs["base_commit"], commit)
    if changed.returncode != 0:
        raise Refused(f"the rejected draft {number} at {commit} is not in the history of the draft branch")
    folder = f"{INTENTS}/{inputs['task']}/"
    paths = [path for path in changed.stdout.decode("utf-8", errors="replace").splitlines() if path and not path.startswith(folder)]
    return int(number), reason.strip(), {path: _git(project, "show", f"{commit}:{path}").stdout.decode("utf-8", errors="replace")
                                         for path in sorted(paths)}


def redraft_rules(folder: str, number: int, reason: str, files: dict[str, str]) -> str:
    """The redraft is a change to the rejected draft: the reason is the change request, everything else stays."""
    parts = [f"This is a redraft. Draft {number} was rejected, and the reason of the human is your change request:\n\n{reason}\n",
             f"Start from draft {number}, whose files follow. Make exactly the changes the reason asks for, and keep everything "
             f"the reason does not name as it is: the same files under the same names, the same tests, criteria, limits and "
             f"paths. Write every file of draft {number} again, changed or unchanged; add, rename or remove a file only if the "
             f"reason asks for it. Then add to {folder}/notes.md (keep what it holds) a heading '## Draft {number + 1}' and, under "
             "it, one line per change you made: the file and the part of the reason it answers. A change the reason did not ask "
             "for is listed there too, with why.\n"]
    parts += [f"--- {path}, as in draft {number} ---\n{content}" for path, content in files.items()]
    return "\n".join(parts)


def instruction(project: Path, inputs: dict[str, Any], files: list[str]) -> str:
    """What the agent is told: the phase, the intent, the answers, the rejected drafts, the forms. Nothing else."""
    folder = f"{INTENTS}/{inputs['task']}"
    task, requirement = inputs["task"], inputs["requirement"]

    def text(name: str) -> str:
        path = f"{folder}/{name}"
        return (project / path).read_text(encoding="utf-8", errors="replace") if path in files else ""

    parts = [f"You draft the task {task} of this project for a human who approves it later. You read the project as it is "
             f"and write files; you run nothing. Write every file in English, in plain words.\n\n"
             f"The intent of the human ({folder}/intent.md):\n\n{text('intent.md')}\n"]
    if inputs["phase"] == "questions":
        parts.append(f"Phase 1, questions. Write {folder}/questions.md and nothing else: at most {MAX_QUESTIONS} questions whose "
                     "answers change the requirement, the task or its acceptance tests, as a numbered list. After each "
                     "question, one line that starts with 'Assumption if not answered:' and says what you will take for "
                     "granted. Ask nothing the project answers itself.\n")
    else:
        parts.append(f"The questions you asked ({folder}/questions.md):\n\n{text('questions.md')}\n\n"
                     f"The answers of the human ({folder}/answers.md):\n\n{text('answers.md')}\n")
        rejected = rejected_draft(project, inputs, text("rejected.md"))
        if text("rejected.md"):
            parts.append(f"Earlier drafts were rejected for these reasons; this draft must meet them:\n\n{text('rejected.md')}\n")
        parts.append(f"Phase 2, draft. Write exactly these files and change no other:\n"
                     f"- requirements/{requirement}.yaml: the requirement; mark every acceptance criterion that rests on an "
                     f"unanswered question with 'Assumption:'.\n"
                     f"- tasks/{task}.yaml: the task, with its limits, its allowed paths and the acceptance tests it names; "
                     f"model: {inputs['model']}.\n"
                     f"- the acceptance tests under tests/acceptance/, new files only, as pytest tests that name the requirement "
                     f"with @pytest.mark.req(\"{requirement}\"); they must fail on the project as it is and pass when the task is "
                     f"done. Never change a file another task names.\n"
                     + (f"- {folder}/notes.md: what you changed compared with the rejected draft, as told below.\n" if rejected else "")
                     + f"\nIf the intent needs more than one change that a human reviews on its own, draft a plan instead of one "
                     f"task: write plans/{inputs['plan']}.yaml in the form below, with {task} as its first task and further tasks "
                     f"with the next free identifiers after the ones under tasks/, each a file tasks/TASK-….yaml of its own with "
                     f"its acceptance tests; a further task names {requirement} or a requirement of its own with the next free "
                     f"identifier under requirements/. Cut small: each task one change a human reads in one sitting; name in "
                     f"`after` the tasks a task needs merged first; the goal and each purpose are what the human reads before "
                     f"one signature. Never change a requirement or a task that exists.\n"
                     + f"\n{FORMS}")
        if rejected:
            parts.append(redraft_rules(folder, *rejected))
    return "\n".join(parts)


def check(args) -> int:
    inputs = checked_inputs()
    project, work = Path(args.project).resolve(), Path(args.work)
    files = check_draft_checkout(project, inputs, Path(args.signers))
    work.mkdir(parents=True, exist_ok=True)
    (work / "instruction.txt").write_text(instruction(project, inputs, files), encoding="utf-8", newline="\n")
    write_json(work / "draft.json", inputs)
    output("model", inputs["model"])
    print(f"draft checkout accepted: {inputs['task']} phase {inputs['phase']}, {len(files)} files of the intent, "
          f"instruction of {len((work / 'instruction.txt').read_bytes())} bytes")
    return 0


# --------------------------------------------------------------------- package

def draft_problems(project: Path, inputs: dict[str, Any], files: list[str]) -> list[str]:
    """Why the files the agent wrote cannot become the draft: a YAML or JSON file that does not parse, a requirement or
    a task that is missing or does not fit its form. Found before the package, so that the job ends with the reason."""
    if inputs["phase"] != "draft":
        return []
    needed = (f"requirements/{inputs['requirement']}.yaml", f"tasks/{inputs['task']}.yaml")
    problems = [f"{path} was not written" for path in needed if path not in files]
    parsed = {}
    for path in files:
        if not path.endswith((".yaml", ".yml", ".json")) or not (project / path).is_file():
            continue
        try:
            text = (project / path).read_text(encoding="utf-8")
            parsed[path] = json.loads(text) if path.endswith(".json") else yaml.safe_load(text)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            problems.append(f"{path} is not valid {'JSON' if path.endswith('.json') else 'YAML'}{_where(exc)}")
    for path, data in parsed.items():
        kind = "requirement" if path.startswith("requirements/") else "task" if path.startswith("tasks/") else None
        if kind is None:
            continue
        form = approval_gate.form_problem(approval_gate.OWNER_SCHEMAS[kind], data)
        if form:
            problems.append(f"{path} does not fit the form of a {kind}: {form}")
        elif data["id"] != Path(path).stem:
            problems.append(f"{path} holds an identifier that does not fit its name")
    plan_path = f"plans/{inputs['plan']}.yaml"
    if plan_path in parsed:
        problems += [f"{plan_path}: {problem}" for problem in plan_problems(parsed[plan_path], inputs, files)]
    return problems


def plan_problems(plan: Any, inputs: dict[str, Any], files: list[str]) -> list[str]:
    """Why the plan the agent wrote is no plan: not its form, or tasks it names that are not files of this draft.
    The core checks the whole form again before it commits; here the agent gets the reason at once."""
    if not isinstance(plan, dict) or plan.get("schema") != "factory/plan/1" or plan.get("id") != inputs["plan"]:
        return ["is not a plan with the identifier the instruction named"]
    tasks = plan.get("tasks")
    if not isinstance(tasks, list) or len(tasks) < 2 or not all(isinstance(t, dict) and TASK.fullmatch(str(t.get("id", ""))) for t in tasks):
        return ["must name at least two tasks, each with its identifier"]
    problems = []
    if tasks[0]["id"] != inputs["task"] or plan.get("intent") != inputs["task"]:
        problems.append(f"must name {inputs['task']} as its intent and first task")
    problems += [f"names {t['id']}, which this draft does not write" for t in tasks if f"tasks/{t['id']}.yaml" not in files]
    attempts = plan.get("attempts")
    if not isinstance(attempts, dict) or type(attempts.get("max")) is not int or not 0 <= attempts["max"] <= MAX_ATTEMPTS:
        problems.append(f"attempts.max must be a whole number from 0 to {MAX_ATTEMPTS}")
    return problems


def _where(exc: Exception) -> str:
    """Line and column of a parse error, never the text around it: the report holds no content of the model."""
    mark = getattr(exc, "problem_mark", None)                                  # yaml.MarkedYAMLError
    if mark is not None:
        return f" (line {mark.line + 1}, column {mark.column + 1})"
    if isinstance(exc, json.JSONDecodeError):
        return f" (line {exc.lineno}, column {exc.colno})"
    return ""


def package(args) -> int:
    work = Path(args.work)
    inputs = read_json(work / "draft.json")
    if not isinstance(inputs, dict):
        raise Refused("the inputs of this job are missing; the check did not run")
    order = {"run": f"{inputs['task']} {inputs['draft_commit']}", "base_commit": inputs["draft_commit"],
             "allowed_paths": allowed_paths(inputs)}
    project = Path(args.project).resolve()
    made = agent_job.make_package(project, Path(args.git_dir).resolve(), order, agent_state(work), args.gitleaks, Path(args.out),
                                  problems_of=lambda files: draft_problems(project, inputs, files))
    write_json(work / "package-state.json", made)
    output("made", "true" if made["made"] else "false")
    print("package made" if made["made"] else f"no package: {made['reason']}")
    return 0


# ---------------------------------------------------------------------- report

def build_report(work: Path) -> dict[str, Any]:
    state = agent_state(work)
    inputs = read_json(work / "draft.json")
    made = read_json(work / "package-state.json")
    return {"schema": REPORT_SCHEMA,
            "task": env("TASK"), "phase": env("PHASE"), "draft_commit": env("DRAFT_COMMIT"), "platform_run": agent_job.platform_run(),
            "steps": {"check": env("CHECK_OUTCOME") or None, "agent": env("AGENT_OUTCOME") or None},
            "inputs_accepted": isinstance(inputs, dict),
            "agent": {"began": state["began"], "exit_code": state["exit_code"]},
            "result": state["result"], "result_readable": state["result_readable"],
            "package": made if isinstance(made, dict) else {"made": False, "reason": "the step that makes the package did not run",
                                                             "secret_found": False}}


def report(args) -> int:
    made = build_report(Path(args.work))
    write_json(Path(args.out) / "draft-report.json", made)
    result = made["result"] or {}
    print(f"report written: check {made['steps']['check']}, agent step {made['steps']['agent']}, exit code {made['agent']['exit_code']}, "
          f"result {result.get('subtype', 'none')}, package {'made' if made['package']['made'] else 'none'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Steps of the drafting job of the AI Software Factory.")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("check")
    for name in ("--project", "--signers", "--work"):
        sub.add_argument(name, required=True)
    sub = commands.add_parser("package")
    for name in ("--project", "--git-dir", "--work", "--gitleaks", "--out"):
        sub.add_argument(name, required=True)
    sub = commands.add_parser("report")
    sub.add_argument("--work", required=True)
    sub.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        return {"check": check, "package": package, "report": report}[args.command](args)
    except Refused as exc:
        print(f"::error::{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
