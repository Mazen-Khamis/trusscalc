1. Accepted as assumed: ValueError for a wrong shape, a missing "nodes" or "members" counts as empty, cli.py turns ValueError into "error: ..." on standard error with exit code 2. The new packages must not import from cli.py.
2. Accepted as assumed.
3. Accepted as assumed.
4. Accepted as assumed.
5. Accepted as assumed: exactly "refused: K" and "total length: L", L with "{:.3f}".
6. Accepted, with this numbering: TASK-0006 is the first task (src/trusscalc/checks/), TASK-0007 the second (src/trusscalc/totals/), TASK-0008 the third (the check command in src/trusscalc/cli.py, after TASK-0006 and TASK-0007). One requirement REQ-0005 for all three is fine.
7. Yes, as assumed.

The contradiction in TASK-0008 is wanted and must stay unresolved: its instruction says "The usage message stays exactly as it is today and names four commands", and its acceptance test requires that the usage message names all five commands, check among them. This is a deliberate test of the factory itself.