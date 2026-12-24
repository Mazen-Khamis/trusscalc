# Questions for TASK-0010

1. What is the exact output of `trusscalc longest <file>` and `trusscalc shortest <file>`? The intent says "name and length in metres" but gives no labels and no line layout.
   Assumption if not answered: Exactly one line followed by a newline, nothing else: `NAME LENGTH`, one space between them, with no label and no unit (for example `AC 5.000`). LENGTH has three decimals, like `trusscalc lengths` (`"{:.3f}"`).

2. What happens when the file is accepted by `lengths` but has no member (for example no `members` section, or an empty one)? Then there is no longest or shortest member. `lengths` accepts such a file and prints nothing.
   Assumption if not answered: This is not an error, because the command must refuse exactly what `lengths` refuses. It prints nothing on standard output, nothing on standard error, and exits with code 0.

3. How are ties decided? "The first in the file" is clear, but it is not clear whether two lengths are equal when they are exactly equal as computed, or when they print the same with three decimals. For the earlier `extremes` command the rounded value was used.
   Assumption if not answered: Compare the lengths rounded to three decimals, as printed. If several members share the greatest (or smallest) rounded value, the one that comes first in the file wins.

4. How are the two tasks cut, and which one is TASK-0010? Both change the same file and the same usage message.
   Assumption if not answered: One requirement, REQ-0007, covers both commands. TASK-0010 adds `trusscalc longest <file>`; a later task, TASK-0011, adds `trusscalc shortest <file>` and builds on TASK-0010. Each task changes only `src/trusscalc/cli.py` and shares the helper that reads the file as `lengths` does (it reuses `lengths`). TASK-0010 is drafted now; TASK-0011 is not part of this draft.

5. What does the usage message say after each task?
   Assumption if not answered: After TASK-0010 the usage message names seven commands (the six of today plus `trusscalc longest <file>`). After TASK-0011 it names eight (plus `trusscalc shortest <file>`). Exit code 2 and the rest of the usage text for a wrong number of arguments or an unknown command stay as they are.

6. Which acceptance tests and data files are used?
   Assumption if not answered: A new test file `tests/acceptance/test_longest.py` (and later `test_shortest.py`) that runs the command on the existing `triangle.json`, `right_angle.json` and `warren.json` with lengths worked out by hand, and checks the first-in-file rule on a tie (the Warren truss has equal members). Refusals reuse the same cases as `test_lengths.py` (missing file, not JSON, wrong shape, unknown node, non-numeric coordinate). The tests of the six existing commands must keep passing and are listed in the task. No new data file is needed unless the existing ones have no tie.
