---
name: tool-python
description: How to run Python for sums, dates, counting, sorting data and checking a result, when Python is switched on.
tools: run_python
---

Python is off unless the owner turned it on (allow_python in config.json). It really runs on the owner's PC, so keep it to calculations and workspace files.

## run_python
Runs a short script in the workspace and gives back what it prints. It stops after 30 seconds.
- Example: {"code": "from datetime import date\nprint((date(2027, 1, 12) - date.today()).days)"}
- Print every result you need: nothing else comes back. Only Python's own library is there.
- Never delete, move or send anything, and never go online with it.
- If it fails: read the last line of the error, fix that and run it once more. "Timed out" means a loop doesn't end or waits for input. If Python is off, work it out step by step and show the sum.
