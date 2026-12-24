# Intent for TASK-0009

created: 2026-12-24T13:28:05Z
base: d923634aeb16a35437d764a02624f714dc4380ab
requirement: REQ-0006
model: claude-sonnet-5-5
plan: PLN-20261224T132805Z-170b75

## Intent

Add a command trusscalc extremes <file> for a truss file in the format of REQ-0001. It prints the member with the greatest tension and the member with the greatest compression, each with its name and its axial force in newtons, in the same number format as forces. If no member is in tension (or compression), it says so for that line.
