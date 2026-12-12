# Intent for TASK-0005

created: 2026-12-12T00:11:29Z
base: 721576e109e1ed3339ab1f8353200bf382681989
requirement: REQ-0004
model: claude-sonnet-5-5

## Intent

Add the command trusscalc members <file> that prints the number of nodes and the number of members of a truss file, as two lines: nodes: N and members: M. An unreadable file prints a line starting with error: and exits with code 2.
