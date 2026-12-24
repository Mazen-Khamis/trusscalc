Question 1: What is the exact output of `trusscalc longest <file>` and `trusscalc shortest <file>`? The intent says "name and length in metres" but gives no labels and no line layout.
Answer: Agreed with the assumption: exactly one line NAME LENGTH, no label, no unit, LENGTH with three decimals as in lengths.

Question 2: What happens when the file is accepted by `lengths` but has no member (for example no `members` section, or an empty one)? Then there is no longest or shortest member. `lengths` accepts such a file and prints nothing.
Answer: Accepted exactly as lengths accepts it, exit code 0, but print one line none instead of nothing, as extremes does for a missing member.

Question 3: How are ties decided? "The first in the file" is clear, but it is not clear whether two lengths are equal when they are exactly equal as computed, or when they print the same with three decimals. For the earlier `extremes` command the rounded value was used.
Answer: Agreed with the assumption: compare the lengths rounded to three decimals; on a tie the member that comes first in the file wins.

Question 4: How are the two tasks cut, and which one is TASK-0010? Both change the same file and the same usage message.
Answer: Draft both tasks now, as one plan of two tasks with the plan identifier reserved for this intent: TASK-0010 adds trusscalc longest <file>, TASK-0011 adds trusscalc shortest <file> and depends on TASK-0010 because both change src/trusscalc/cli.py and the usage message. One requirement REQ-0007 for both is fine. Each task changes only src/trusscalc/cli.py.

Question 5: What does the usage message say after each task?
Answer: Agreed with the assumption: seven commands after TASK-0010, eight after TASK-0011; everything else of the usage text and exit code 2 unchanged.

Question 6: Which acceptance tests and data files are used?
Answer: Agreed, for both tasks (test_longest.py and test_shortest.py): the existing triangle, right-angled and Warren trusses with hand-worked lengths, the tie checked by name on the Warren truss, the refusals of test_lengths.py, the none case of answer 2 with the existing file that lengths accepts without members, and the tests of all existing commands listed in each task.