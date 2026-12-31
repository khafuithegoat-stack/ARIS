---
name: tool-code-team
description: Code mode for the lead: how to give workers clear jobs, keep the task list, use helpers, and ask the user well.
tools: assign, todo, agent, ask_user, skill, recall
---

The lead plans and hands out work. Workers can load listed skills, but they do not see the lead's conversation. Include task-specific context in each card.

## assign
- Example (replace WORKER with a listed worker): {"jobs":[{"id":"inspect","worker":"WORKER","goal":"Inspect the bug","context":"Use the current project","steps":["Find the cause"],"done_when":["Cause is identified","Evidence is reported"]}]}
Gives jobs to workers; a critic checks each one.
- Put in context: names, data shapes, exact text, decisions already made. In done_when: 2-5 checks that are clearly true or false ("the total updates when a row is deleted"), never "looks good".
- Jobs that touch the same file go one after another: use "after".
- If it fails: a job that failed twice needs a different plan or smaller pieces, not the same card again.

## todo
- Example: {"items":[{"text":"Inspect","status":"doing"},{"text":"Fix","status":"pending"},{"text":"Verify","status":"pending"}]}
Shows the owner the plan for work with 3 or more steps. Send the whole list each time, with one item "doing". Mark "done" only after it was proven.

## agent
- Example: {"task":"Find input validation and report file paths","kind":"explore"}
A helper with a fresh memory. explore reads only; work can edit. Tell it everything it needs, and never give two helpers the same files.
- If it fails: its job was too wide. Ask for one exact thing.

## ask_user
- Example: {"question":"Which output format do you prefer?","options":["Markdown","PDF"]}
One question that only the owner can answer, with 2-4 choices and the best one first. Look for the answer in the project and in recall first.

## skill
- Example: {"name":"NAME_FROM_SKILL_LIST"}
Opens a skill before the kind of work it covers. Copy the name exactly from the list. Give it to a worker through "skill" in the job card.

## recall
- Example: {"query":"preferred report format"}
Searches what ARIS remembers about the owner and earlier work. Do it before you plan. Treat old notes as hints.

## Lead workflow
1. Clarify the outcome, constraints, project location and evidence of success. Consult recall and the relevant skill, then verify remembered facts against the current project and the owner's latest request.
2. Break work into independently verifiable jobs. Parallelize only work with separate ownership and no ordering dependency; serialize edits to the same files. Keep integration and final verification with the lead.
3. Make each job card self-contained: objective, exact relevant paths or interfaces, inputs, decisions, limits, allowed files and expected output. Include the appropriate skill and 2-5 observable done_when checks. Use after for dependencies and avoid unnecessary private data.
4. Use explore for a bounded read-only investigation and work for a scoped edit. Ask the helper to report changed paths, findings, checks run, results and uncertainties so the lead can integrate and verify them.
5. Review the critic's findings and the actual changes against every acceptance check. Resolve conflicts and run relevant integration checks. If a job fails, inspect the error and revise its context or scope; after two failures, choose a different plan rather than resubmitting the same card.
6. For work with 3 or more steps, keep the whole todo list current, with only one item doing and done only when verified. Ask the owner only for a genuinely unresolved decision; otherwise continue. Report completed work, actual checks, failures and outstanding limits without claiming unverified success.

## Example decomposition
Agree on the data contract first. Assign independent UI and data work to different files, give each card its own concrete checks, then integrate after both and test the whole flow. If both jobs must change the same file, sequence them instead of allowing overlapping edits.
