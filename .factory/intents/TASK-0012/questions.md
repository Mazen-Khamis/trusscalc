# Questions for TASK-0012

1. What exactly does `trusscalc summary <file>` print? The existing `members` command prints `nodes: N` and `members: M`, each on its own line. Should `summary` print four labelled lines in the order nodes, members, supports, loads (`nodes: 4`, `members: 5`, `supports: 2`, `loads: 1`), and nothing else?
   Assumption if not answered: Yes. Four lines, `label: number`, in the order nodes, members, supports, loads, each ending with a newline, with no unit and no other text.

2. What is counted as "supports"? The file lists supports per node, and each node can fix the direction x, y or both. Is the number of supports the number of nodes that have a support entry, or the number of fixed directions (the reaction count that `reactions` prints)? For example, a pin fixed in x and y, plus a roller fixed in y, gives 2 by the first reading and 3 by the second.
   Assumption if not answered: Count the entries in the "supports" section, which is the number of supported nodes (2 in the example). This matches how nodes and members are counted by key.

3. What is counted as "loads"? Is it the number of entries in the "loads" section, which is the number of loaded nodes? Or should a load of [0, 0] be left out?
   Assumption if not answered: Count the entries in the "loads" section, whatever their values. A load of [0, 0] still counts.

4. How strict is `summary` about the file? `members` needs the "nodes" and "members" sections and refuses a file without them. `lengths` and `longest` treat a missing section as empty. Should `summary` print 0 for a missing section, such as "supports" or "loads", or refuse the file? Should it check that members, supports and loads name known nodes, and should it refuse a truss that is not statically determinate?
   Assumption if not answered: A missing section counts as 0, so `summary` accepts any file with a JSON object on top and objects in the sections it finds. A wrong shape (a section that is not an object, a support that is not a list, a load that is not a pair) is refused. It does not check node names or whether the truss is determinate, and it does not solve the system.

5. How does `trusscalc total-length <file>` treat a member that names an unknown node? The `total_length` function used by `check` skips such a member quietly. `lengths` and `longest` refuse the file with exit code 2.
   Assumption if not answered: "Same style as longest" means the same refusals as `lengths`. A member with an unknown node, a wrong shape or a non-numeric coordinate gives exit code 2, nothing on standard output, and an `error:` message on standard error. It does not skip the member.

6. What does `total-length` print, and what does it print when there are no members? `longest` prints one line, `NAME LENGTH`, with no label and no unit, and prints `none` when there is no member.
   Assumption if not answered: It prints one line with only the number, to three decimals (for example `11.211` for the triangle, `12.000` for the right-angled truss, `26.422` for the Warren truss). The sum is rounded once, as in REQ-0005, not summed from lengths already rounded. With no member it prints `0.000` with exit code 0, not `none`.

7. How should the work be split, and what should the usage message say? "After the first" suggests `summary` is done first and `total-length` second. REQ-0007 changed the usage message in two steps, from seven to eight commands.
   Assumption if not answered: One requirement (REQ-0008) with two groups of acceptance criteria. `summary` comes first, then `total-length`. The usage message names ten commands in the end (the eight of today, plus `summary` and `total-length`), and goes from eight to nine to ten in the same two steps. Wrong argument counts and unknown commands still give the usage message and exit code 2. The other eight commands keep their behaviour.
