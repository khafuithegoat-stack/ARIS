---
name: google-sheets
description: Work with connected Google Sheets by discovering current actions, validating inputs, and checking results.
---

# Google Sheets
Use this skill for spreadsheet tasks through the connected Google Sheets service. A skill is guidance, not a connection or permission.
If Sheets is unavailable, say so and ask the owner to connect it. Do not claim a connection merely because this skill exists.

## Discover the action
Call app_find with {"query":"read rows in Google Sheets"} or a concise description of the requested Sheets operation. It returns matching actions and their arguments.
Choose the returned Sheets action whose description matches the task. Inspect required names and types; never guess a slug, parameter, Enum or capability. If missing, search again or ask.

## Run and verify
app_run executes a discovered action: {"tool":"SLUG_FROM_APP_FIND","args":{}}. This is a shape, not a runnable example; replace the slug and supply the returned required arguments.
Identify the spreadsheet, tab, range and intended operation from the request and available results. Ask if the target or values are ambiguous; check types, row order, headers and formulas before writing.
For changes, respect the owner's instructions and connector permission checks. Preserve unrelated cells and formulas. Treat writes to shared sheets as sharing; do not bypass a denial.
Read the result and, when supported, read back the affected range. Check values and dimensions; report what changed and any uncertainty. Do not blindly retry a timed-out append or write, which may have succeeded.