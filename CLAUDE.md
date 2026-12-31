# ARIS

ARIS is a lightweight multi-agent "hive mind" harness for small local models, starting with 4B to 8B abliterated GGUF models. It began as **Hive v1** (`hive.py`, `ui.html`, `config.json`, `README.md`), built in a claude.ai chat. If those files aren't in this folder yet, ask the user for `hive.zip` and unzip it here.

Goal: get frontier-like reliability out of weak models through structure, so the harness does the steering and the model only fills small, validated pieces.

## The user and how to work with them

- For every app built, set it up fully on the user's PC: install its dependencies, add a desktop icon, and make it launch smoothly.

- Builds apps with AI tools.
- Wants direct answers: no preamble, no recaps, no restating the question.
- When editing, show only the changed parts or a diff unless asked for the full file.
- If a task is ambiguous, ask ONE clarifying question first.
- Pick the lightest approach that works: no extra deps, files or tools unless they clearly add value.

## Hardware constraints (design for these)

- Everyday Windows laptop with integrated graphics. **No dedicated GPU.**
- Limited RAM, much of it often in use. Only ONE model can be loaded at a time, and 8B is the ceiling.
- Inference is CPU (or Vulkan on the iGPU), so it's slow: roughly 4B at 10-15 tok/s and 8B at 4-7 tok/s. Every model call is expensive, so minimise calls and prompt length.
- Internet can be slow or metered, so avoid big downloads and online dependencies at runtime.

## Models (llama.cpp `llama-server`, managed by ARIS, OpenAI-compatible API on http://localhost:1234/v1)

| Use | Model (Q4_K_M GGUF) | Settings |
|---|---|---|
| Default, tools, code, facts | mradermacher/Huihui-Qwen3-4B-Instruct-2507-abliterated-GGUF | temp 0.7 (0.3-0.5 for code), top_p 0.8, top_k 20 |
| Writing and roleplay | mlabonne/gemma-3-4b-it-abliterated-v2-GGUF | temp 1.0, top_p 0.95, top_k 64, min_p 0.05 |
| Hard reasoning (slow) | mlabonne/Meta-Llama-3.1-8B-Instruct-abliterated-GGUF | temp 0.6, top_p 0.9 |

- Context length: 4096-8192.
- Repeat penalty: 1.05-1.1.
- Switching models makes LM Studio reload, which costs time, so default to a single model.
- The model ID in `config.json` must match LM Studio's identifier from its Developer tab.

## Architecture (Hive v1)

- Everything is a single Python file (`hive.py`) using only the stdlib (urllib, sqlite3, http.server, threading).
- Flow: **Queen** plans 1-4 tasks with roles (researcher, analyst, coder, writer) and dependencies. **Workers** run sequentially. A **Critic** reviews each result and allows one retry with feedback. The **Queen** then synthesises the final answer, which is skipped when there's only one task.
- Every worker step is one forced-JSON call: `{thought, action, args, answer, facts}`. Calls use `response_format: json_schema`, fall back to prompt-only JSON if the server rejects it, and retry with the error message.
- Tools: recall, remember, list_files, read_file, write_file and run_python. File tools are sandboxed to `workspace/`. `run_python` is off by default (`allow_python`).
- Guards: step budget (`max_steps`), detection of repeated identical actions, a forced finish on the last turn, and clipped observations.
- Shared memory lives in SQLite (`hive.db`) as a `facts` table with an FTS5 index. Workers save up to 3 facts on finishing, and relevant facts are injected into the planner's and workers' prompts. It persists across runs.
- Web UI (`ui.html`, on the liquid-glass skill: see UI look) is served by `python hive.py` at localhost:8765. It polls `/events?since=N`, and the other endpoints are `/run`, `/memory`, `/status` and `/critic`. Events come from `log(..., kind=...)` through `LISTENERS`.
- **Model manager** (`ModelManager` in `hive.py`): ARIS runs `llama-server` (llama.cpp) itself. It lists the `.gguf` files in `llama_server.models_dir` (default `~/Downloads`), starts or switches them from the model pill in the UI top bar (endpoints `GET /models` and `POST /model`), and waits on `/health`. It remembers the last model in `aris_state.json`, autostarts it, and stops the server when ARIS exits. Server output goes to `llama-server.log`. It also works with an external server such as LM Studio, which the UI shows as "external".
- **Install and launch:** `setup.bat` runs `setup.ps1`, which installs Python (from python.org when winget is missing) and downloads a pinned, hash-checked llama.cpp build from GitHub (CPU, or Vulkan with a real graphics card) into `tools/llama`. This PC has NO winget, and its `python` may be the Microsoft Store stub, so never rely on either. It then creates ARIS shortcuts on the Desktop and in the Start menu (`pythonw hive.py`, icon `aris.ico`). Under pythonw, output goes to `aris.log`. The power button calls `POST /quit`, which stops llama-server and exits. Launching again while ARIS is running just opens the browser.
- Run modes: `python hive.py` (UI), `python hive.py "goal"`, `--chat`, `--memory`.
- v1 was tested end to end only against a mock server, not yet against a real model.

- **NVIDIA models** (`Cloud` in `hive.py`, config `"cloud"`): with a key saved in the UI (kept in `secrets.json`, never print or commit it), every role uses NVIDIA's API first and the local model is the fallback. Role lists are name fragments matched against NVIDIA's live model list. It stays under 36 requests a minute, fails over between models, and the Critic uses a different model from the worker. Cloud runs get 8x the context (`Hive.room`) and 14 steps. This overrides the "keep prompts short" rule only while NVIDIA is on.
- **Proactivity** (`proactive.py`, data in `proactive.db`, config `"proactive"`): a 15-second heartbeat runs due watches (`brief`, `goal`, `remind`, `page`, `folder`). The model decides whether a change is worth telling. Results go to the "For you" tab and Windows notifications. **Suggested jobs run only after the user presses OK; keep it that way.** Page text and file names are untrusted data. `run_python` is refused in scheduled jobs. `hive.py --background` starts without opening the browser.
- The server rejects requests from other websites (`allowed()` checks Host and Origin). Keep this when adding phone access, and add a login.

- **Code mode** (`coder.py`, `code.js`, config `"code"`): a Claude Code style agent using native tool calls, NVIDIA only. `Hub` holds `Session`s (one folder each, saved in `code_sessions/<id>/`). `Session.turn` = restore point, then `loop` (model, tools, repeat), then a review by a second model (the Critic switch), up to 2 rounds. Tools are `READ_TOOLS`, `EDIT_TOOLS`, `MAIN_TOOLS`; each body is `t_<name>` and returns (text, extras).
  - Permission modes: plan, ask, edits (default), full. `DANGER` commands ask in every mode. It is a seat belt, not a sandbox.
  - Extras in Claude Code's formats: `ARIS.md`/`CLAUDE.md`/`AGENTS.md` notes, `skills/` (folders or `.skill` files), `commands/*.md`, and `mcp.json` (stdio servers, ARIS's own file only, never a project's).
  - Every tool call must get a tool reply or the API rejects the chat: `mend()` guarantees it.
  - Not built: hooks, pasting images into the chat, editing notebooks, remote (HTTP) MCP servers.

- **Team mode** (the default in Code mode; `team.json`, `t_assign`, `_job`, `judge` in `coder.py`): the owner's design, keep it. The **lead** (strongest NVIDIA model) only thinks: it reads, recalls memory and sends job cards through `assign`; it has no edit or run tools. **Workers** are smaller, faster models, each with a fixed job, order of work and standards in `team.json`, and they see only their card. The **critic** (a different model) marks each card's checks true or false from evidence. Failed once: same worker fixes it. Failed twice: the `fixer` (strongest model) takes over. No usable verdict counts as not passed. Never soften that.
  - Up to 3 jobs run side by side; jobs that share a file are put in order. Config `"side_by_side"`.
  - Speed: routine roles run with thinking off, slow models are sorted last from live timings, files and memory are put in the prompt up front, and the local model stays unloaded while NVIDIA works.
  - The Hive tab uses the same idea: the Queen writes `steps` and `done_when` per task, the critic checks them, independent tasks run together.

- **`test_page`** (`page.js`, Node's built-in WebSocket, no packages): runs a page in hidden Chrome/Edge, runs the worker's steps, reports page errors and anything off screen or squashed on a wide screen and at 390px, and saves two screenshots in the session folder. Workers must use it instead of installing test packages.
- Lessons from the first real run (16 Dec 2026): lead checks must not use `&&` raw (`ps_and` converts it, a badly written check is ignored rather than failing the job); absolute paths inside the project don't count as "outside"; the final review runs with thinking off, 2 models and 150 s at most; a model that stalls is moved down the list (`blame`).

- **localdive** (Skydive alternative, github.com/EschatiaLabs/localdive): installed by `Install localdive.bat`, connected through `mcp.json` as an MCP server. Only the `operator` worker in `team.json` should use it; the lead has no MCP tools. ARIS's MCP client refuses localdive's confirmation requests, so localdive refuses risky actions (send, pay, delete). Keep it that way. `ARIS Dive` on the desktop runs `localdive up` (voice overlay).

- **Core, content and video editor** (2026-12-19, see `BUILD_PLAN.md`):
  - `brain.py`: cache, router, critic, Higher Thought.
  - `content.py`: platform specs, `taste.md`, repurpose, shorts, review queue, and `Studio` behind `/content/*` and `content.js`.
  - `editor/` is a git **submodule** of the owner's ai-video-editor repo. Never copy its files into this repo: its Engineer and memory backup need their own git.
  - The editor runs from its install (`config "editor.home"`, which has the venv, power-ups and projects) on port 8766 through `editor_bridge.py`.
  - ARIS reads its `out/` exports, borrows its ffmpeg, and sends clips to its upload API or `inbox/`. ARIS never posts anything.

- **Security layer** (2026-12-28, a friend's work, merged and repaired):
  - `securedb.py` / `securefile.py`: every `.db`, `secrets.json` and `code_sessions/*/session.json` is DPAPI-encrypted. Open them only through `ProtectedSQLite` and `load_json`/`save_json`, never plain `sqlite3` or `json`. The database lives in memory and is saved whole on each commit, so keep commits few and stores small.
  - `serverguard.py`: a session cookie per start, given by `/` and `/classic`. Anything outside the page that calls ARIS uses `hive.page_opener()`. Body limit 1 MiB; bigger paths go in `LARGE`.
  - `safeproxy.py`: ARIS's browser only reaches public addresses.
  - `planner.py`: trims the Queen's plan. It must keep `n` and `deps`, or workers stop waiting for each other.
  - `config.py`: the only loader for `config.json`.
  - The Critic: no usable verdict is asked for once more, then shown as "not checked". It never counts as passed, and it never starts a round of fixes.
  - `tests/test_merge.py` guards what broke the first time. Always start the real app after a change; unit tests alone missed a crash at launch.

- **Memory** (2026-12-28, `memory.py`, inside `hive.db`): learned facts sit in boxes (`owner`, `projects`, `lessons` 180 days, `notes` 30 days); files fill the boxes `self`, `skills` and `files` (the `knowledge/` folder). Search joins words (FTS5) and meaning (bge-small through a second llama-server on port 8769, 37 MB, fetched once). Without the model, words still work. Use `board.brief()` for prompts and `board.recall()` for plain lists; never read the tables directly. Old notes are set aside, never deleted.
- **Self-knowledge:** `guide/self/*.md`, found with `guide.about()`. When a feature changes, change its note too.
- **Tool skills:** `skills/tool-*/SKILL.md`, one `## tool` section per tool. When a tool fails, `skills.tip()` adds its "Example" and "If it fails" lines to the error. A new tool needs a section: `tests/test_memory.py` checks that none is missing.
- **Combined answers:** `Hive.run` keeps the task numbers the Critic couldn't check (`unchecked`) or never passed (`unfinished`), and labels the answer from those, not from its words.
- **Wrong-format replies** (`LLM._json`, 2026-12-28): `parse_json` repairs single backslashes, stray commas and two objects in one reply; `filled` adds only harmless step fields, never a verdict's. Online models are held to JSON (`response_format`) for plans and verdicts at once, and for worker steps only on a retry, because a worker may put a whole file after its JSON. A retry goes to another model (`avoid`). A worker that still fails doesn't end the job: the answer names the part ("partly done"). `aris.log` shows what the model wrote.
- **Giving memory back** (2026-12-28, config `"rest_minutes"`, 5; 0 = never): after that long without work, both llama-servers sleep and wake by themselves (`--sleep-idle-seconds`; the 4B goes from about 6 GB to 0.1 GB, back in 3 to 5 s, longer on a cold disk), the call voices are dropped (`Voice.rest`) and a hidden browser closes (`Browser.rest`; a visible one may be in use, so it stays). `hardware.lean_args` adds only options that `llama-server --help` lists. `/health`, `/props` and `/v1/models` don't wake it. Anything that asks a model a question does, so never poll with one. `-ctk/-ctv q8_0` would save another 0.5 GB but seemed to read prompts slower in tests, so it is off.
- **Finding, windows, questions, logs** (2026-12-31, from the owner's real log):
  - `find_files` / `pcfiles.find`: names only, in Desktop, Documents and Downloads; hyphens and spaces don't count. `Hive.fetch` opens "my blue harbor project" without a model. `open_file` opens the owner's files only if they are in `hive.found`; never programs, and web files ask first.
  - `Hands.find` accepts "Title (app)", hidden characters in Edge titles, and a changed tab title when only one window of that browser is open. Between two it never guesses.
  - `asks_able`: "can you access X?" is answered, never carried out, even if the Critic rejects the reply. The Critic is told which apps are connected (`abilities`).
  - `prove.is_game`: only real games get played; "log level" once made a log page fail.
  - `logbook.py` + the Logs tab (`more.js`, `/logs`): repeated problems are one entry. Data in `activity.json` (encrypted). A new kind of error gets a line in `MEANING`.

## UI look: the owner's liquid-glass skill (don't reinvent it)

- The UI uses the owner's **liquid-glass** skill: Apple-style glass painted by WebGL (`lg/liquid-glass.js`) under every `[data-glass]` element, with tokens and flat components from `lg/liquid-glass.css` and the Inter font in `lg/fonts/`.
- `hive.py` serves `/lg/*`, plus `/backdrop`, which returns the Windows wallpaper (config `"backdrop"`: `"wallpaper"`, `"aurora"` or a picture path).
- **Panes:** the top bar, the agents, chat and memory panels, and the Run button (`data-glass="accent"`, violet `#A08CFF`). Everything inside a pane is flat (`--lg-fill`). Menus use `.lg-frost`.
- Follow the skill's rules (fine flat panes, no outlines, no glass on glass, no sparkle icons) and its rejected list.
- Never rebuild the look from the video editor's old flat CSS (`#050507`, yellow accent). That style was replaced on 2026-12-04.
- If the skill is installed, read it before any UI change. Its notes are also in its `references/design.md`.

## Design principles (keep these)

1. The harness controls the flow, and the model only fills small schema-checked slots.
2. Keep prompts short. Every token costs seconds on CPU.
3. Use few tools per agent, with constrained output (JSON schema or GBNF grammars).
4. Validate everything, retry with the specific error, and cap retries.
5. Keep memory external with small top-k retrieval, never long contexts.
6. Agents run sequentially on one model, so "hive" means shared memory plus a blackboard, not parallel processes.
7. Stay stdlib-first. Add a dependency only if it clearly earns its place.

## Roadmap (suggested order)

1. **Real-model shakedown:** run `setup.bat`, then run v1 with Qwen3 4B, then fix JSON and schema issues and tune prompts and temperatures for each role.
2. **Eval set:** 10-20 fixed goals with expected checks, plus a script that scores runs, so prompt and harness changes can be measured.
3. **UX:** a stop button, streamed tokens (SSE), and conversation history that survives server restarts (events are in-memory now). The model picker is done.
4. **Skills:** small markdown files (prompt plus 2 examples plus allowed tools) loaded by keyword match.
5. **More tools:** web_fetch and search (optional, offline-safe), and ask_user for human-in-the-loop.
6. **Multiplayer:** rooms where friends join the UI via LAN, Tailscale or Cloudflare Tunnel, with @mentions to wake specific agents and per-user permissions.
7. **Later:** LoRA fine-tunes on logged successful runs (needs a rented GPU or Colab), and optional embeddings for memory.

## Safety lines (non-negotiable)

- Never generate sexual content involving minors.
- Never give step-by-step help for mass-casualty weapons (biological, chemical, nuclear or radiological).
- `run_python` executes on the user's PC and is not a real sandbox. Keep it opt-in.
