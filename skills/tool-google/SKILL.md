---
name: tool-google
description: How ARIS works with the owner's Gmail, Calendar and Drive on the private path, and what it can't do there.
tools: search_mail, read_mail, save_draft, see_calendar, event_page, add_event, find_files, read_file
---

A question about mail, calendar or Drive goes by itself to a private helper that uses only the model on this PC. Other workers never see that data. If a worker gets such a job, it says the owner should ask for it directly in Chat ("what's in my inbox?").

## search_mail
Gmail search words. Examples: is:unread in:inbox, from:ama newer_than:7d, subject:invoice, has:attachment.
- If it fails: nothing found means use fewer words, or drop the date.

## read_mail
Reads one email by the id from search_mail. Always read it before saying what it says or answering it.
- If it fails: ids come only from the latest search, so search again.

## save_draft
Saves a draft. It never sends: tell the owner the draft is waiting in Gmail. No blanks such as [Your Name].
- If it fails: an answer needs the email's id; a new mail needs "to" and "subject", and only an address the owner gave.

## see_calendar
Shows events for a period, a date like 2027-01-12, or words. Work out "Friday" to a date first.
- If it fails: check the date is written year-month-day. The private link can be some hours behind.

## event_page
Fills in a new event on a page; the owner presses Save. Say it is ready, not that it is added. Never guess the time: ask.

## add_event
Adds an event after the owner's yes. Only when Calendar is connected through Composio.
- If it fails: use event_page.

## find_files
Finds Drive files by words in their name, or the newest ones when left empty.
- If it fails: try one word. Only the connected folder is searched.

## read_file
Reads a file by its id, with words to look for.
- If it fails: a Google Doc is only a shortcut there, so the owner has to download it as Word or PDF. Scans have no text to read.
