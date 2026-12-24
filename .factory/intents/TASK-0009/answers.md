Question 1: What is the exact output of `trusscalc extremes <file>`? The intent gives no labels, no line order and no wording for the "none" case.
Answer: Agreed with the assumption: exactly two lines, tension: NAME FORCE then compression: NAME FORCE, FORCE formatted as in forces (one decimal, -0.0 shown as 0.0), the compression force keeps its minus sign, and tension: none / compression: none if there is no such member.

Question 2: What counts as "in tension" and "in compression"? A force of exactly zero, or one that prints as `0.0` after rounding, is neither.
Answer: Decide on the value as printed, not on the unrounded one: a member is in tension if its force rounded to one decimal is greater than 0.0, in compression if it is less than 0.0. A member that prints as 0.0 is in neither group. Reason: the solver leaves rounding residues such as 1e-13 on zero-force members; they must not count as tension or compression.

Question 3: What if two members have the same greatest force?
Answer: Compare the rounded values (one decimal) as well. If several members share the greatest rounded value, the member that comes first in the file wins. Add one test with a tie (a symmetric truss) that checks the name.

Question 4: Which files are refused, and how?
Answer: Agreed: the same refusals as forces (unreadable file, invalid JSON, wrong shape, not statically determinate): exit code 2, nothing on standard output, a message on standard error starting with error:. No special rule for a truss without members: extremes accepts exactly the files forces accepts and refuses exactly the files forces refuses; for an accepted file without members it prints tension: none and compression: none with exit code 0.

Question 5: Should the usage message name the new command?
Answer: Agreed with the assumption.

Question 6: Which acceptance tests and data files are used?
Answer: Agreed with the files and values, with two corrections. First, compression forces keep their minus sign (answer 1): the triangle's compression line is -6009.3, not 6009.3. Second, check the names in the tie cases too: with answer 3 the comparison is on the rounded value and the first member in the file wins, so for the triangle and the Warren truss the expected name is the first of the tied members in the order of the file; these are the tests of the tie rule. For no_members.json, expect what answer 4 says: the same outcome as forces gives for that file.

Question 7: How is the work split and numbered, and are the other commands guarded?
Answer: Agreed with the assumption.