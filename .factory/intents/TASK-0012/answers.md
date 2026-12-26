Question 1: What exactly does `trusscalc summary <file>` print? The existing `members` command prints `nodes: N` and `members: M`, each on its own line. Should `summary` print four labelled lines in the order nodes, members, supports, loads (`nodes: 4`, `members: 5`, `supports: 2`, `loads: 1`), and nothing else?
Answer: Yes. Four lines, label: number, in the order nodes, members, supports, loads, nothing else.

Question 2: What is counted as "supports"? The file lists supports per node, and each node can fix the direction x, y or both. Is the number of supports the number of nodes that have a support entry, or the number of fixed directions (the reaction count that `reactions` prints)? For example, a pin fixed in x and y, plus a roller fixed in y, gives 2 by the first reading and 3 by the second.
Answer: The number of entries in the "supports" section, that is the number of supported nodes (2 in your example).

Question 3: What is counted as "loads"? Is it the number of entries in the "loads" section, which is the number of loaded nodes? Or should a load of [0, 0] be left out?
Answer: The number of entries in the "loads" section, whatever their values; a load of [0, 0] still counts.

Question 4: How strict is `summary` about the file? `members` needs the "nodes" and "members" sections and refuses a file without them. `lengths` and `longest` treat a missing section as empty. Should `summary` print 0 for a missing section, such as "supports" or "loads", or refuse the file? Should it check that members, supports and loads name known nodes, and should it refuse a truss that is not statically determinate?
Answer: As you assume: a missing section counts as 0; a wrong shape is refused with exit code 2; no check of node names, no check of determinacy, no solving.

Question 5: How does `trusscalc total-length <file>` treat a member that names an unknown node? The `total_length` function used by `check` skips such a member quietly. `lengths` and `longest` refuse the file with exit code 2.
Answer: As you assume: the same refusals as lengths and longest (exit code 2, nothing on standard output, an error: message on standard error). Never skip a member.

Question 6: What does `total-length` print, and what does it print when there are no members? `longest` prints one line, `NAME LENGTH`, with no label and no unit, and prints `none` when there is no member.
Answer: As you assume: one line with only the number, three decimals, the sum rounded once; 0.000 with exit code 0 when there is no member.

Question 7: How should the work be split, and what should the usage message say? "After the first" suggests `summary` is done first and `total-length` second. REQ-0007 changed the usage message in two steps, from seven to eight commands.
Answer: One requirement, REQ-0008, with two groups of acceptance criteria and two tasks in one plan: the first task adds summary (usage names nine commands), the second adds total-length (usage names ten commands) and starts only after the first is merged. Wrong argument counts and unknown commands keep the usage message and exit code 2; the other eight commands keep their behaviour.