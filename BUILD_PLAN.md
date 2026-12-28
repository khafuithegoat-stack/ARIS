# ARIS build plan

Agreed scope (2026-12-18, confirmed 2026-12-19): one shared core with modes on top (chat assistant,
coding agent, background-work agent, computer-control agent), light enough for this laptop
(no GPU, one local model at a time).

**Target:** about 75-80% of Opus-level results at NVIDIA free-tier cost.

**How:**
- Easy work goes to small, fast local models (LM Studio / llama-server, 4B-8B).
- Only the hard parts go to the biggest NVIDIA model.
- A critic checks every result against explicit benchmarks.
- Answers are cached, so nothing is paid for twice.
- **Higher Thought:** a stronger model turns a prompt into a *schematic* (steps plus checkable
  benchmarks) that a small model then has to meet.

The first real pipeline is **content**: video editor → repurpose per platform → scheduler,
for podcasts and high-volume shorts, steered by a taste guide. Phone access comes later.
The liquid-glass UI stays.

Rules that hold for every piece:
- Stdlib first.
- No secrets, models, logs, databases or runtime data in git.
- Nothing is posted publicly without the owner pressing OK.
- Each piece ships with tests that run offline, using stand-in models.

## Part 2 (added 2026-12-19): Skydive and Duet replacements, feature for feature

The owner asked for the two modes the first plan left thin: **computer control** (a Skydive
replacement) and the **assistant** (a Duet replacement). They come with permissions, the owner's own
devices, and connectors. Built on `nightly/2026-12-19-phase2`; the things that need no accounts come first.

**Already in ARIS before Part 2** (so it is extended, not rebuilt):
- **Assistant:** morning brief at 07:30, quiet hours (22-7), reminders, routines ("goal" watches on a
  schedule), page and folder watches with triage, a For you inbox where jobs run only after OK,
  Windows toasts, a daily budget for background model jobs, and a Memory tab (view only).
- **Computer control:** the Code tab's operator drives localdive (installed, but its models never
  finished downloading). The Code tab already asks Yes / No / Always before risky actions, per session.

### Phase 5: foundations
20. **Memory you control.** View, edit and delete every fact ARIS remembers about you, with the source and date shown.
21. **Permissions and action log (`permissions.py`).**
    - Per app and per action: always, ask first, or never.
    - Anything that pays, sends, deletes, signs in or submits always asks first; "always" can't be chosen for those.
    - One approval queue the UI and (later) the phone answer.
    - Every action is logged, with who asked, what ran, and the answer.
22. **Tasks page.** Every job (Hive goals, background routines, computer-control runs) with its state
    (working, ready for you, stopped, done), its steps and a summary. A Stop button on running ones.

### Phase 6: computer control (Skydive replacement)
23. **Screen and input (`screen.py`, stdlib + ctypes).**
    - See: screenshots of the Windows screen.
    - Act: move, click and scroll the mouse, type text, press keys, open apps by name, and list or focus windows.
    - Every action goes through permissions (21).
24. **Operator loop.** A goal becomes steps: look at the screen, decide (vision model), act, check.
    - Steps are shown live with their screenshots, and the Stop button works at any step.
    - Vision runs on a local model if one fits this laptop; otherwise NVIDIA's vision role.
25. **Browser driving.** Multi-step web tasks in a separate browser profile: open, read, click, fill, wait.
    Sign-ins and submits always ask first.

### Phase 7: assistant (Duet replacement)
26. **Background workers that report back.** Results land on the Tasks page and in For you; "ready for you" when a job needs the owner.
27. **Check-ins only when needed.** Silent when nothing matters, and quiet hours are respected; the brief collects the rest.
28. **Channels per subject** (for example Content, School, Money). Each keeps its own thread of tasks and notes, and all share one memory.
29. **Routines, reminders and watches** in one place, with natural-language times ("every weekday at 8").

### Phase 8: devices
30. **Full laptop control** through Phase 6.
31. **Hive as a phone web app.**
    - Installable (manifest and service worker), with notifications and approvals on the phone.
    - Reached over Tailscale, with a login.
    - NVIDIA answers when the laptop is off. *(needs Tailscale signed in on both devices)*

### Phase 9: connectors (read and draft; drafts wait for the owner's Send)
32. Gmail, Calendar, Drive. 33. GitHub. 34. WhatsApp, Slack. *(each needs the owner to sign in or paste their own key)*

## Status (2026-12-19, end of the night)

- **Done, with offline tests:** 1-14, 16, and the first step of 19. Everything is on `nightly/2026-12-19`, PR #1.
- **15 covered by mapping, not a rewrite.**
  - Chat (Hive tab) and background jobs (`proactive.py`) run through `hive.LLM`, so they get the core from piece 14.
  - The coding agent (`coder.py`) already has its own checks, critic, retry and fixer, and its operator does the computer control. It shares `hive.Cloud` with the rest.
- **Waiting on the owner:**
  - 17 needs Tailscale installed and signed in on the laptop and phone.
  - 18 needs an account and API keys for each platform.
  - The LoRA half of 19 needs real approved posts first.
- **Never done without the owner:** the first real-model eval run (`python evals.py`, with LM Studio on).

## Pieces, in order

Each piece is small, testable on its own, and lands on a nightly branch through a draft PR.

### Phase 1: shared core (`brain.py`)
1. **Answer cache.** SQLite (`cache.db`, ignored by git), keyed by a hash of tier, messages, schema and
   temperature, with a TTL. Only answers that passed the critic are stored.
   Test: a hit makes no model call; expiry works; a failed answer is not cached.
2. **Router.** A free heuristic (no model call) scores a prompt and picks a tier:
   `local`, then `cloud_fast`, then `cloud_big`. It accepts a hint override and falls back when a tier is down.
   Test: easy and hard prompts land on the right tiers; the fallback ladder works.
3. **Benchmarks and critic.** Checks written as data. Free programmatic checks (length, words,
   hashtags, must include, regex, JSON fields, …) run first. Then one model-judged call covers any
   "judge" criteria. No usable verdict counts as a fail.
   Test: each check type passes and fails correctly; a broken judge reply means fail.
4. **Higher Thought (schematize).** For hard prompts the big model writes a JSON schematic
   (`steps`, `checks`), which is cached. The small tier executes it.
   Test: the schematic is parsed and validated; bad schematics are rejected.
5. **Pipeline `Brain.run`.** Cache → route → schematize (if hard) → execute → critic →
   retry with the exact failures → escalate one tier → cache. Stats are counted per tier.
   Test: an end-to-end run with stand-in backends covers pass first time, pass after retry,
   escalation, and cache hit.
6. **Backends.** Local OpenAI-compatible server (LM Studio / llama-server) and NVIDIA through
   `hive.Cloud`. Each tier is mapped to models in config `"brain"`. A real-model smoke test runs
   when LM Studio is up.

### Phase 2: content pipeline (`content.py`)
7. **Taste guide.** `taste.md`, edited by the owner, is loaded into every content prompt and
   becomes judge checks.
8. **Platform specs.** X, Threads, LinkedIn, Instagram, TikTok, YouTube, YouTube Shorts and Facebook,
   with hard limits as programmatic checks (character limits, hashtag ranges, title length, hook length).
9. **Repurpose.** One source (podcast transcript, article, idea) becomes one post per platform,
   each through `Brain.run` with its platform spec.
10. **Shorts finder.** A timestamped transcript becomes N clip candidates (start, end, hook, why).
    Validation covers time range, 15-60 s duration and no overlaps.
11. **Clip cutter.** ffmpeg cuts and reframes to 9:16 (only when ffmpeg is installed; no download
    at runtime). Clips that cannot be cut are skipped.
12. **Scheduler queue.** `content.db` holds drafts, then approved, then posted. It plans posting slots
    per platform per day. Posting only happens after approval, and real platform posting is a later
    piece (needs accounts and keys).
13. **Endpoints and UI.** `/content/*` in `hive.py` plus a Content tab in the liquid-glass UI
    (repurpose, review drafts, approve).

### Phase 3: core everywhere
14. Use `Brain` inside the Hive tab's workers and critic (cache plus routing), behind config flags.
15. Modes on the one core: chat assistant, coding agent (`coder.py`), background agent
    (`proactive.py`), computer control (localdive operator). Each mode is a thin layer of
    prompts, tools and specs.
16. Eval set: 10-20 fixed goals with checks, plus a scorer, to measure how close we get to the target.

### Phase 4: later
17. Phone access. The laptop stays the brain; the phone opens the web UI over Tailscale; a login is
    added (the `allowed()` checks stay); NVIDIA is the fallback when the laptop is off.
18. Real posting connectors per platform.
19. Learning: log runs that passed, use them as few-shot examples, and later LoRA.
