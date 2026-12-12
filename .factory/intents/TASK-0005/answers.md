\# Answers for TASK-0005



1\. Only count. Accept the assumption: refuse only an unreadable file, invalid JSON, a top level that is not an object, or "nodes" or "members" that is not an object.

2\. A missing "nodes" or "members" section is the wrong shape: `error:` on standard error, nothing on standard output, exit code 2, as for `lengths`. An empty object counts as 0 and gives `nodes: 0` or `members: 0` with exit code 0.

3\. Yes, as assumed.

4\. No, as assumed.

5\. Yes to both, as assumed.

6\. Yes, exactly that.

7\. Reuse the existing files as assumed, and add two small data files for the hard cases: one with empty "nodes" and "members" objects (expects `nodes: 0`, `members: 0`, exit code 0) and one without a "members" section (expects `error:` and exit code 2).

