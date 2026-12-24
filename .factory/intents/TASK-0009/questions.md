# Questions for TASK-0009

1. What is the exact output of `trusscalc extremes <file>`? The intent gives no labels, no line order and no wording for the "none" case.
   Assumption if not answered: Exactly two lines, each followed by a newline, nothing else. First `tension: NAME FORCE`, then `compression: NAME FORCE`. FORCE is formatted like in `forces` (one decimal, `-0.0` shown as `0.0`), and the compression force keeps its minus sign (for example `compression: BC -10000.0`). If there is no such member, the line is `tension: none` or `compression: none`.

2. What counts as "in tension" and "in compression"? A force of exactly zero, or one that prints as `0.0` after rounding, is neither.
   Assumption if not answered: Tension means the computed force is greater than 0, compression means it is less than 0, both tested on the unrounded value. A member with force 0 is in neither group. So a truss whose largest force is `0.0` prints `none` for that line, and a tiny force such as 0.04 N is still printed as `0.0`.

3. What if two members have the same greatest force?
   Assumption if not answered: The member that comes first in the file wins. Equal means exactly equal as computed. The tests do not depend on the tie rule: they compare the force, and the name only where the greatest force is unique.

4. Which files are refused, and how?
   Assumption if not answered: The same as for `forces`: a file that cannot be read, is not valid JSON, has the wrong shape, or is not statically determinate is refused with exit code 2, nothing on standard output, and a message on standard error that starts with `error:`. A truss with no members is not an error: it prints `tension: none` and `compression: none` with exit code 0.

5. Should the usage message name the new command?
   Assumption if not answered: Yes. The usage message names all six commands: forces, reactions, lengths, members, check and extremes. There is no contradiction to keep this time. The usage text and exit code 2 for a wrong number of arguments or an unknown command stay as they are, apart from the added command.

6. Which acceptance tests and data files are used?
   Assumption if not answered: One new test file, `tests/acceptance/test_extremes.py`, that runs the command on the existing `triangle.json`, `right_angle.json` and `warren.json`. Expected values come from the hand-worked forces in `test_forces.py`: triangle tension AB 3333.3 and compression 6009.3 (AC and BC tie in theory, so only the force is checked), right-angled truss tension AC 8000.0 and compression BC -10000.0, Warren truss tension 7211.1 and compression -7211.1 (ties in theory, so only the force is checked). Two new small data files are added: one truss with no member in tension and one with no member in compression, and the `none` lines are tested with them. The existing `not_determinate.json` and `no_members.json` are reused for the refusal and empty cases.

7. How is the work split and numbered, and are the other commands guarded?
   Assumption if not answered: One new requirement `requirements/REQ-0006.yaml`, and one task, `tasks/TASK-0009.yaml`, that changes only `src/trusscalc/cli.py`. The new code may reuse `solve_all` or `solve` and `_fmt`. The task lists `test_extremes.py` and also the tests of the five existing commands (`test_forces.py`, `test_reactions.py`, `test_lengths.py`, `test_members.py`, `test_check_command.py`), so that they must keep passing.
