# Livin Developer Guide — Memory & LLM JSON Structures

This document defines the exact data structures stored in `memory/` and returned by `send_to_llm()`.

---

## Execution Flow (1000 Cycles Max)

```text
user_query = get_user_query(message)
history_chat = append_chat_history("user", user_query)
tasks_history = load_tasks_memory()

for cycle in range(1, 1001):
    1. image = screenshot()
    2. response = send_to_llm(user_query, image, history_chat, tasks_history)
    3. actions = extract_actions(response) -> results = execute_tools(actions)
    4. tasks_history = update_tasks_memory(cycle, user_query, response, results)
    5. if response.get("completed") is True: break
```

All core functions live in `flow_functions.py`. `server.py` only calls them in sequence.

---

## 1. Sample LLM JSON Response (`response`)

```json
{
  "status": "executing",
  "current_step": "Open Chrome and wait for it to load",
  "reason": "Chrome is not open yet, so I will launch it and wait 3 seconds.",
  "completed": false,
  "final_message": null,
  "tools": [
    {
      "function_name": "click",
      "arguments": { "x": 500, "y": 1055, "button": "left" }
    },
    {
      "function_name": "wait",
      "arguments": { "seconds": 3 }
    },
    {
      "function_name": "screenshot",
      "arguments": {}
    }
  ]
}
```

When the task is complete:

```json
{
  "status": "completed",
  "current_step": "Done",
  "reason": "Notepad is open and visible on screen.",
  "completed": true,
  "final_message": "Notepad is now open.",
  "tools": []
}
```

---

## 2. Sample `memory/tasks_memory.json`

Each cycle appends one entry containing the LLM response and the exact output of `execute_tools()`:

```json
[
  {
    "cycle": 1,
    "timestamp": "2026-12-26T08:00:00Z",
    "user_query": "open notepad",
    "llm_response": {
      "status": "executing",
      "current_step": "Click Start menu",
      "reason": "Desktop is visible; clicking Start menu to search for Notepad.",
      "completed": false,
      "final_message": null,
      "tools": [
        {
          "function_name": "click",
          "arguments": { "x": 960, "y": 1055, "button": "left" }
        },
        {
          "function_name": "wait",
          "arguments": { "seconds": 1 }
        }
      ]
    },
    "tool_results": [
      { "tool": "click", "status": "success", "result": null },
      { "tool": "wait", "status": "success", "result": { "waited_seconds": 1.0 } }
    ]
  }
]
```

---

## 3. Sample `memory/chat_history.json`

```json
[
  {
    "role": "user",
    "content": "open notepad",
    "timestamp": "2026-12-26T08:00:00Z"
  },
  {
    "role": "assistant",
    "content": "Notepad is now open.",
    "timestamp": "2026-12-26T08:00:12Z"
  }
]
```
