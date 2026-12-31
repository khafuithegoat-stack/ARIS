---
name: tool-files
description: How to make, read, save and open files with ARIS's file tools: documents, notes, pages, copies on the Desktop, Documents or Downloads.
tools: list_files, find_files, read_file, write_file, save_to_pc, open_file
---

ARIS has two places. The workspace is its desk: it works there freely. The owner's Desktop, Documents and Downloads are where finished things go.

Usual order: write_file, then save_to_pc with "from", then open_file. Check a file with read_file before you change it.

## list_files
Shows up to 100 workspace files. Use it when you don't know a file's exact name. It doesn't see the owner's own folders: that is find_files.
- Example: {}
- If it fails: an empty list means nothing was made yet, or the file was only saved outside the workspace. Look in "Files already in the workspace" too.

## find_files
Finds the owner's own files and folders by name, in Desktop, Documents and Downloads. Always use this to find something on the PC; never the screen, a terminal or the web.
- Example: {"name": "blue harbor"}. Add "where": "downloads" to look in one place. Spaces, hyphens and capitals don't matter.
- Then open_file with the full path it gave: {"path": "C:\\Users\\PC\\Downloads\\blue-harbor"}. A folder opens in File Explorer. Programs aren't opened this way.
- It sees names only, not what is inside a file.
- If it fails: try one word of the name. If that finds nothing either, say it isn't in those three places; don't guess a path.

## read_file
Reads one workspace file. Always read a file before changing it, and change only what was asked.
- Example: {"path": "budget-planner.html"}
- Long files are cut. If you see "[cut", don't write the file back from what you saw: the missing part would be lost.
- If it fails: use list_files and copy the exact name, with its ending. A full C:\ path works only inside the workspace.

## write_file
Creates a file or replaces all of it. There is no "add to the end": write the whole file again.
- Example: {"path":"plan.md","content":"# Plan\n1. Review the requirements."}  Put the complete file text in content; write_file replaces the whole file.
- Name it after what it is, with an ending. An app, game or page is one .html file with its CSS and JavaScript inside.
- No placeholders and no "rest stays the same".
- If it fails: the path must stay inside the workspace, so use a plain name, not C:\ or "..".

## save_to_pc
Puts a finished file where the owner looks. where is desktop, documents or downloads.
- A workspace file: {"where": "desktop", "from": "snake-rush.html"}. New text: {"where": "documents", "name": "School/notes.txt", "content": "..."}.
- It never writes over the owner's files. If the name is taken it adds (2), so report the path it gives back, not the one you asked for.
- If it fails: give the name an ending such as .txt, .md, .html or .csv. Typed text can't become .docx, .pdf or .xlsx: use .md, .html or .csv and say so. Only one folder deep. Programs (.exe, .bat, .ps1) are refused.

## open_file
Shows a file on the owner's screen: workspace files, ones ARIS saved, and files or folders find_files just found.
- Example: {"path": "snake-rush.html"}
- "Will open by itself as soon as the check is done" is success: go on and finish. Don't open it again and don't use the computer for it.
- If it fails: when no window shows it, say that and give its full path. Don't claim it is open.

## Safe file workflow
1. Decide whether the request concerns an ARIS workspace file or a finished copy on the PC. list_files finds only workspace files; an empty or truncated list is not proof that a PC file is absent.
2. For an existing workspace file, identify the exact name and extension, then read_file before editing. If the output is marked [cut], do not write that partial view back; obtain the complete content through a supported route or report the limitation.
3. Construct complete content before write_file: it replaces rather than appends. Preserve everything outside the requested change and choose an appropriate extension. Read the result when possible to check content and filename.
4. For a deliverable, save_to_pc using from for an existing workspace file, or name and content for new text. Choose the requested destination and a supported extension. Record the returned path, including any collision suffix.
5. Use open_file if the owner wants the deliverable shown. Treat its deferred-open success as success rather than repeating it. Report the actual path and any failure or unverified result honestly.

Example: To revise notes.md and put a copy in Documents, list and read the workspace file, preserve its full contents while changing only the requested text, write the complete revision, then save from that workspace name. Report the returned path.