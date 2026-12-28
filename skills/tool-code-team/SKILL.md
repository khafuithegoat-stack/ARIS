---
name: tool-code-team
description: Code mode for the lead: how to give workers clear jobs, keep the task list, use helpers, and ask the user well.
tools: assign, todo, agent, ask_user, skill, recall
---

The lead thinks and hands out work. A worker sees only its own card, so anything not written there doesn't exist for it.

## assign
Gives jobs to workers; a critic checks each one.
- Put in context: names, data shapes, exact text, decisions already made. In done_when: 2-5 checks that are clearly true or false ("the total updates when a row is deleted"), never "looks good".
- Jobs that touch the same file go one after another: use "after".
- If it fails: a job that failed twice needs a different plan or smaller pieces, not the same card again.

## todo
Shows the owner the plan for work with 3 or more steps. Send the whole list each time, with one item "doing". Mark "done" only after it was proven.

## agent
A helper with a fresh memory. explore reads only; work can edit. Tell it everything it needs, and never give two helpers the same files.
- If it fails: its job was too wide. Ask for one exact thing.

## ask_user
One question that only the owner can answer, with 2-4 choices and the best one first. Look for the answer in the project and in recall first.

## skill
Opens a skill before the kind of work it covers. Copy the name exactly from the list. Give it to a worker through "skill" in the job card.

## recall
Searches what ARIS remembers about the owner and earlier work. Do it before you plan. Treat old notes as hints.
