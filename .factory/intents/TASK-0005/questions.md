# Questions for TASK-0005

1. Should `trusscalc members` check the content of the file, or only count? For example, a member that names a node that does not exist, a node with bad coordinates, or a member with zero length. Today `lengths` refuses such files with `error:` and exit code 2.
   Assumption if not answered: The command only counts the entries of "nodes" and "members". It does not check coordinates or member ends. It refuses a file only when it cannot be read, is not valid JSON, is not a JSON object, or has "nodes" or "members" that is not an object.

2. What should the command print when "nodes" or "members" is missing from the file, or is an empty object?
   Assumption if not answered: A missing or empty section counts as 0. The output is still two lines, for example `nodes: 0` and `members: 0`, with exit code 0.

3. Does "unreadable" also cover a file that is not valid JSON, or that has the wrong shape (for example a JSON list at top level)?
   Assumption if not answered: Yes. This is the same as for `forces` and `lengths`. Such a file gives `error:` on standard error, nothing on standard output, and exit code 2.

4. Should the command need supports or loads, or check that the truss is statically determinate?
   Assumption if not answered: No. As with `lengths`, only "nodes" and "members" are used, and a truss that is not statically determinate still gets its counts.

5. Should the usage message, which names the commands today, also name `members`? And should the existing commands `forces`, `reactions` and `lengths` keep exactly their present behaviour?
   Assumption if not answered: Yes to both. The usage message names all four commands, and the other three commands do not change.

6. Is the output format exactly `nodes: N` on the first line and `members: M` on the second, with plain decimal integers, one space after the colon, a newline after each line, and nothing else on standard output?
   Assumption if not answered: Yes, exactly that.

7. Which test files should the acceptance tests use?
   Assumption if not answered: The existing files `triangle.json` (3 nodes, 3 members), `right_angle.json`, `warren.json` (5 nodes, 7 members) and `not_determinate.json` are reused. A new test file `tests/acceptance/test_members.py` and a new requirement file `requirements/REQ-0004.yaml` are written. No new data files are added.
