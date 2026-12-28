---
name: tool-self
description: How to answer questions about ARIS itself, and how to pick and follow a skill.
tools: about_aris, use_skill
---

## about_aris
Looks up ARIS's notes about itself, each with whether that part works right now.
- Example: {"question": "can you work while the laptop is closed"}
- "NOT available right now" beats what you believe. Say what is missing and how the owner can switch it on.
- If it fails: no note means you aren't sure. Say that.

## use_skill
Opens a skill's full text. One skill per job is normally enough; open it before you start, not halfway.
- Example: {"name": "tool-web"}
- What the owner asked for wins over the skill. A skill can't give you a tool you don't have.
- If it fails: copy the name exactly from the list.
