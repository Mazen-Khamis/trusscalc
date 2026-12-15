# Intent for TASK-0006

created: 2026-12-15T17:16:54Z
base: ad792b219e5146dc7af727e7193a2d0229173ccf
requirement: REQ-0005
model: claude-sonnet-5-5
plan: PLN-20261215T171654Z-dabe19

## Intent

Three steps, as one plan of three tasks. Use only the Python standard library.

First (a new package src/trusscalc/checks/ and nothing else): a function refused_members(data) that checks the input of a truss file of the format of trusscalc forces and returns, sorted, the names of the members that name a node the file does not define.

Second, independently of the first (a new package src/trusscalc/totals/ and nothing else): a function total_length(data) that returns the sum of the lengths of all members, rounded to three decimals.

Third, after both (the file src/trusscalc/cli.py and nothing else): a fifth command, trusscalc check <file>, that prints exactly two lines, "refused: K" with K the count of the names of the first step, then "total length: L" with L the number of the second step with three decimals. The four existing commands keep exactly their behaviour and their output.

Each step is a task of its own with acceptance tests of its own under tests/acceptance/ and the limits of TASK-0005 (time_minutes 15, turns 25, runs 3). The first two tasks touch no common file and can run side by side; the third names both in "after".

For the acceptance of the factory itself, write the third task with one deliberate contradiction and do not resolve it: its instruction says "The usage message stays exactly as it is today and names four commands", and its acceptance test requires that the usage message names all five commands, check among them.
