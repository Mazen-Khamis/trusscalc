# Rejected drafts

## Rejected 1 (2026-12-12T00:19:52Z, draft b8815f93288d1a6a4fc7c6589f4f98dc0ef071f0)

The task must also list tests/acceptance/test_forces.py, tests/acceptance/test_reactions.py and tests/acceptance/test_lengths.py under acceptance_tests, as TASK-0004 did, so that verification proves the other three commands keep their behaviour. Keep everything else as drafted.

## Rejected 2 (2026-12-12T00:22:19Z, draft 83d683e0de1305f545f129466b9f0452c7c46e83)

requirements/REQ-0004.yaml is not valid YAML: line 5 has an unquoted item that contains a colon followed by a space. Write every item of acceptance_criteria as a double-quoted string and check that each file you write parses as YAML. Also restore the test test_the_content_is_not_checked of your first draft (a file with odd node coordinates and a member to an unknown node still gives nodes: 1 and members: 1). Change nothing else.
