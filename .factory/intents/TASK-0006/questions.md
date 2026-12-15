# Questions for TASK-0006

1. What should `refused_members(data)` do when the data has the wrong shape? For example: the top level is not an object, "nodes" or "members" is missing or not an object, or a member is not a list of two items. The two new packages cannot import from `cli.py` without a circular import once `cli.py` imports them.
   Assumption if not answered: The function raises `ValueError` with a short message for a wrong shape. A missing "nodes" or "members" section counts as empty. `cli.py` turns `ValueError` into `error: ...` on standard error with exit code 2.

2. What counts as "names a node the file does not define"? A member end that is not a string (for example a number) is not a node name at all.
   Assumption if not answered: A member is refused when at least one of its two ends is not a key of "nodes". An end that is not a string counts as undefined. A member is listed once, even if both ends are undefined. Coordinates are not checked.

3. What does `total_length(data)` do for a member that names an unknown node, for bad coordinates, or for a file without members?
   Assumption if not answered: Members with an unknown node are skipped by the sum, so `check` can still print both lines for a file with refused members. Bad coordinates (not two finite numbers) raise `ValueError`. No members gives `0.0`. The result is `round(sum, 3)`.

4. For `trusscalc check <file>`, which files are refused with `error:` on standard error, nothing on standard output, and exit code 2?
   Assumption if not answered: Only a file that cannot be read, is not valid JSON, or has the wrong shape from questions 1 and 3. A file with refused members is not an error: it gets the two lines and exit code 0.

5. What is the exact output format of `check`? Does `L` use the same `{:.3f}` form as `lengths`?
   Assumption if not answered: Exactly `refused: K` then `total length: L`, each followed by a newline, nothing else. K is a plain integer. L is formatted with `"{:.3f}"` (for example `12.000`). Both are plain, with one space after the colon.

6. Which acceptance test files and data files are used?
   Assumption if not answered: Three new test files: `tests/acceptance/test_checks.py`, `tests/acceptance/test_totals.py` and `tests/acceptance/test_check_command.py`. The first two call the functions directly. The third runs the command. Existing data files (`triangle.json`, `right_angle.json`, `warren.json`) are reused. One new data file with a member that names an undefined node is added for tasks 1 and 3. A new requirement file `requirements/REQ-0005.yaml` is written, and `tasks/TASK-0006.yaml` is the third task with its two siblings numbered by the plan.

7. In task 3, should the acceptance tests also guard the four existing commands, as in TASK-0005?
   Assumption if not answered: Yes. The third task lists `test_forces.py`, `test_reactions.py`, `test_lengths.py` and `test_members.py` as acceptance tests next to its own. The only test about the usage message is the one that names all five commands, as the intent says.
