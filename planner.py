"""Bound planner output before it enters worker prompts."""
from token_count import estimate_tokens

MAX_TASKS = 8
MAX_TASK_CHARS = 1200
MAX_BULLET_CHARS = 300


def normalize(out, goal, roles, max_tasks=4, budget_tokens=1800):
    budget = max(128, min(int(budget_tokens), 12000))
    limit = max(1, min(int(max_tasks), MAX_TASKS))
    role_names = tuple(roles)
    raw = out.get("tasks", []) if isinstance(out, dict) else []
    tasks, used, seen = [], 0, set()
    for i, item in enumerate(raw[:limit] if isinstance(raw, list) else [], 1):
        if not isinstance(item, dict):
            continue
        task = str(item.get("task") or goal)[:MAX_TASK_CHARS]
        role = item.get("role") if item.get("role") in roles else role_names[0]
        bullets = lambda key, count: [str(x)[:MAX_BULLET_CHARS] for x in item.get(key, [])[:count] if isinstance(x, (str, int, float))] if isinstance(item.get(key), list) else []
        n = item.get("n") if type(item.get("n")) is int and item["n"] not in seen else i
        while n in seen:
            n += 1
        wants = item.get("depends_on") if isinstance(item.get("depends_on"), list) else []
        # a task may only wait for one planned before it, so two can never wait for each other
        deps = list(dict.fromkeys(d for d in wants if type(d) is int and d in seen))
        candidate = {"n": n, "role": role, "task": task,
                     "steps": bullets("steps", 5), "done_when": bullets("done_when", 4), "deps": deps}
        cost = estimate_tokens(str(candidate))
        if used + cost > budget:
            remaining = budget - used
            if remaining < 32:
                break
            candidate["steps"], candidate["done_when"] = [], []
            allowance = max(32, remaining * 3)
            candidate["task"] = candidate["task"][:allowance]
            cost = estimate_tokens(str(candidate))
            if used + cost > budget:
                break
        tasks.append(candidate)
        seen.add(n)
        used += cost
    if not tasks:
        fallback = str(goal)[:min(MAX_TASK_CHARS, max(1, budget - 32))] or "Complete the requested task."
        candidate = {"n": 1, "role": role_names[0], "task": fallback, "steps": [], "done_when": [], "deps": []}
        while estimate_tokens(str(candidate)) > budget and len(candidate["task"]) > 1:
            candidate["task"] = candidate["task"][:max(1, len(candidate["task"]) - 16)]
        tasks = [candidate]
    return tasks
