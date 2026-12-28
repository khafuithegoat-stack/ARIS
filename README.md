# Hive

A tiny hive-mind harness for small local models. It's one Python file with no installs.

## How it works

1. **Queen** splits your goal into 1-4 small tasks and gives each one a role (researcher, analyst, coder, writer).
2. **Workers** do one task each, in order. Every turn is one forced-JSON step: think, then use a tool or finish. Later workers see earlier workers' results.
3. **Critic** checks each result and sends it back once with specific fixes if it's wrong.
4. **Queen** merges everything into one answer.
5. **Shared memory:** workers save short facts to a SQLite memory that every agent searches. It persists between runs, so the hive keeps learning.

Everything runs through one model server, one call at a time, so it fits in 15 GB RAM.

## Setup

**One click:** double-click `setup.bat`. It installs Python if it's missing, installs llama.cpp, adds an **ARIS** icon to your Desktop and Start menu, and opens ARIS. After that, just use the icon. To quit, use the power button in the top bar, which also stops the model.

Manual setup:

1. Run `setup.bat`, or put a llama.cpp Windows build in `tools\llama`.
2. Keep your `.gguf` files in Downloads, or set `llama_server.models_dir` in `config.json`.
3. Run `python hive.py`. ARIS starts llama-server with your last model, or with `default_model` the first time. Switch models from the model pill in the top bar.

LM Studio or Ollama also work: start their server yourself, and ARIS will use it.

Commands:

```
python hive.py                 # opens the web UI at http://localhost:8765
python hive.py "your goal"     # terminal only
python hive.py --chat          # terminal chat
python hive.py --memory        # print shared memory
```

## The core and the content pipeline

- **`brain.py`** is the shared core:
  - It caches answers.
  - It routes each prompt to a tier: easy work goes to the local model, medium work to fast NVIDIA models, hard work to the biggest NVIDIA model.
  - A critic checks every answer against explicit checks, then it retries with the exact failures and escalates a tier if needed.
  - **Higher Thought:** for hard prompts the big model writes the steps and checks, and a cheaper model does the work.
- **`content.py`** plus the **Content** tab turns a transcript, article or idea into one post per platform. Each post is checked against the platform's limits and your `taste.md`. It also finds short-clip moments in a timestamped transcript. Drafts wait for your OK, and nothing is posted automatically.
- **The AI video editor** is linked at `editor/` (a git submodule; clone ARIS with `--recurse-submodules`). The Content tab can:
  - start it beside ARIS
  - list its finished videos
  - turn a video into posts
  - find clips, cut them to 9:16 with the editor's ffmpeg, and send them back to it

  It runs from its own install, set in `config.json` under `"editor"`.
- **`evals.py`** runs 12 fixed tasks and scores them, so changes can be measured.

```
python brain.py --route "your prompt"   # which tier would answer (no model call)
python content.py repurpose notes.txt   # draft posts into the review queue
python content.py clips episode.srt     # find short clips (cuts them too if ffmpeg is installed)
python evals.py                         # score ARIS on the eval set
python -m unittest discover -s tests    # offline tests
```

See `BUILD_PLAN.md` for the order of the work.

## The UI

The UI uses a liquid-glass design. The left panel shows each agent and what it's doing live. The middle is the conversation, with an expandable activity log for each run. The right panel is the hive's shared memory, which you can search. The Critic switch in the top bar turns review on or off. The UI runs only on your PC (localhost) and needs no internet.

## Tuning

- **Different model per role:** add keys to `models`, such as `"writer": "<gemma id>"`, `"queen"` or `"critic"`. Every model switch reloads in LM Studio, so keep one model unless the quality gain is worth the wait.
- **Faster:** set `"use_critic": false` and `"max_tasks": 2`.
- **Let agents run code:** set `"allow_python": true`. Code runs on your PC inside the `workspace` folder, but it is not a true sandbox.
- **Your own system prompt:** put it in `base_prompt`, and keep it short.
- **Ollama:** set `base_url` to `http://localhost:11434/v1`.
- **Plain JSON mode:** if your server doesn't support JSON schema mode, Hive switches to plain JSON prompting automatically.

## Memory and skills

- **Memory** is sorted into boxes: about you, projects, lessons and job notes. It is searched by words and by meaning, on your own PC. Say "remember that ..." to save something, and edit, move or forget anything on the Memory tab.
- **Knowledge folder:** put documents in `knowledge/` and ask about them. While online models are on, the passages that fit your question are sent to them.
- **Skills** in `skills/` teach ARIS how to do a kind of job. The `tool-...` ones cover its own tools.
- After 5 minutes without work the model on your PC gives its memory back (about 6 GB for a 4B model) and wakes by itself on the next question. Change it with `"rest_minutes"` in `config.json`; 0 keeps it loaded.
- The meaning search needs a 37 MB model (bge-small-en-v1.5, MIT licence), which is downloaded once. Turn it off with `"memory": {"meaning": false}` in `config.json`.

## Your data and security

- **Encrypted on disk:** chats, memory, tasks, drafts, the action log, Code sessions and the NVIDIA key are locked to your Windows account (Windows DPAPI). Plain files from an older ARIS are converted the first time this version starts, and older versions can't read them afterwards.
- **Going back, moving PC or backing up:** close ARIS and run `python securedb.py export decrypted-backup`. The copies are not encrypted, so delete them when you're done.
- **Local server:** only ARIS's own window can talk to it (a cookie per start, same-origin checks, size limits).
- **ARIS's browser** goes through a small proxy that refuses addresses on your PC and home network.
- **Not a sandbox:** commands in the Code tab run with your full Windows rights, which is why every command asks first, even in full mode.

Needs Python 3.11 or newer.
