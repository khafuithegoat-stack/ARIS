---
name: tool-files
description: How to make, read, save and open files with ARIS's file tools: documents, notes, pages, copies on the Desktop, Documents or Downloads.
tools: list_files, read_file, write_file, save_to_pc, open_file
---

ARIS has two places. The workspace is its desk: it works there freely. The owner's Desktop, Documents and Downloads are where finished things go.

Usual order: write_file, then save_to_pc with "from", then open_file. Check a file with read_file before you change it.

## list_files
Shows up to 100 workspace files. Use it when you don't know a file's exact name. It doesn't see the owner's own folders.
- Example: {}
- If it fails: an empty list means nothing was made yet, or the file was only saved outside the workspace. Look in "Files already in the workspace" too.

## read_file
Reads one workspace file. Always read a file before changing it, and change only what was asked.
- Example: {"path": "budget-planner.html"}
- Long files are cut. If you see "[cut", don't write the file back from what you saw: the missing part would be lost.
- If it fails: use list_files and copy the exact name, with its ending. A full C:\ path works only inside the workspace.

## write_file
Creates a file or replaces all of it. There is no "add to the end": write the whole file again.
- Example: {"path": "statistics revision plan.md", "content": ""} and then the whole file in one ``` block.
- Name it after what it is, with an ending. An app, game or page is one .html file with its CSS and JavaScript inside.
- No placeholders and no "rest stays the same".
- If it fails: the path must stay inside the workspace, so use a plain name, not C:\ or "..".

## save_to_pc
Puts a finished file where the owner looks. where is desktop, documents or downloads.
- A workspace file: {"where": "desktop", "from": "snake-rush.html"}. New text: {"where": "documents", "name": "School/notes.txt", "content": "..."}.
- It never writes over the owner's files. If the name is taken it adds (2), so report the path it gives back, not the one you asked for.
- If it fails: give the name an ending such as .txt, .md, .html or .csv. Typed text can't become .docx, .pdf or .xlsx: use .md, .html or .csv and say so. Only one folder deep. Programs (.exe, .bat, .ps1) are refused.

## open_file
Shows a file on the owner's screen. Only workspace files and ones ARIS saved.
- Example: {"path": "snake-rush.html"}
- "Will open by itself as soon as the check is done" is success: go on and finish. Don't open it again and don't use the computer for it.
- If it fails: when no window shows it, say that and give its full path. Don't claim it is open.
