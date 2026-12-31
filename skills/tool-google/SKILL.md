---
name: tool-google
description: How ARIS works with the owner's Gmail, Calendar and Drive on the private path, and what it can't do there.
tools: search_mail, read_mail, save_draft, see_calendar, event_page, add_event, find_files, read_file
---

A question about mail, calendar or Drive goes by itself to a private helper that uses only the model on this PC. Other workers never see that data. If a worker gets such a job, it says the owner should ask for it directly in Chat ("what's in my inbox?").

## search_mail
  Example: {"query":"is:unread in:inbox"}
Gmail search words. Examples: is:unread in:inbox, from:ama newer_than:7d, subject:invoice, has:attachment.
- If it fails: nothing found means use fewer words, or drop the date.

## read_mail
  Example: {"id":"ID_FROM_SEARCH_MAIL"}
Reads one email by the id from search_mail. Always read it before saying what it says or answering it.
- If it fails: ids come only from the latest search, so search again.

## save_draft
- Example: {"body":"DRAFT_TEXT","to":"OWNER_PROVIDED_ADDRESS","subject":"SUBJECT"}
Saves a draft. It never sends: tell the owner the draft is waiting in Gmail. No blanks such as [Your Name].
- If it fails: an answer needs the email's id; a new mail needs "to" and "subject", and only an address the owner gave.

## see_calendar
- Example: {"when":"date","date":"2027-01-12"}
Shows events for a period, a date like 2027-01-12, or words. Work out "Friday" to a date first.
- If it fails: check the date is written year-month-day. The private link can be some hours behind.

## event_page
- Example: {"title":"Meeting","date":"2027-01-12","time":"10:00","minutes":"30","place":"Office"}
Fills in a new event on a page; the owner presses Save. Say it is ready, not that it is added. Never guess the time: ask.
- If it fails: check the date and time with the owner. Do not claim that an event was saved.

## add_event
- Example: {"title":"Meeting","date":"2027-01-12","time":"10:00","minutes":"30","place":"Office"}
Adds an event after the owner's yes. Only when Calendar is connected through Composio.
- If it fails: report the error and check whether the event was added before retrying. Never retry a denied request.

## find_files
- xample: {"query":"budget"}
Finds Drive files by words in their name, or the newest ones when left empty.
- If it fails: try one word. Only the connected folder is searched.

## read_file
- Example: {"id":"ID_FROM_FIND_FILES","query":"budget"}
Reads a file by its id, with words to look for.
- If it fails: a Google Doc is only a shortcut there, so the owner has to download it as Word or PDF. Scans have no text to read.

## Private Google workflow
1. Route mail, calendar and Drive questions to the private helper. Other workers do not inspect or relay that data; if assigned such a job, ask the owner to request it directly in chat.
2. Mail: search_mail finds candidates using Gmail search terms. Select the correct result and use its current search id with read_mail to read one message before summarizing or drafting. If results are ambiguous, narrow or ask; do not invent details.
3. Drafts: for a reply, use the email id and base the draft on what was read. For a new message, provide the owner's intended address, subject and body. Do not insert placeholders or claim it was sent: save_draft only creates a Gmail draft.
4. Calendar: resolve words like "Friday" to an explicit date and check the requested period with see_calendar. Ask for missing time or other essential details. event_page prepares a page for the owner to save; add_event adds only after the owner's yes and only with Composio connected. Report the actual outcome.
5. Drive: use find_files with a distinctive name word, or leave it empty for the newest files. Select the right result and give its id and relevant words to read_file. Search is limited to the connected folder; a scanned document has no searchable text, and a Google Doc shortcut requires a Word or PDF download.
6. Recovery: if no mail or file is found, try fewer words. Re-search for a fresh mail id. Check calendar dates and allow for link delay. Explain connection or format limits rather than asserting that the item does not exist.
