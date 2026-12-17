import time
import json
from extract_ui import extract_ui
from routers import chat_completion
from tools import click, left_click, right_click, move_cursor, press_key, press_keys, long_press_key, type_text, drag

PROVIDER = "gemini"  # options: "openai", "groq", "gemini", "hf", "openrouter"
MODEL = None       # set a model string or leave None to use the provider's default
AVAILABLE_ACTIONS = {
    "click": click,
    "left_click": left_click,
    "right_click": right_click,
    "move_cursor": move_cursor,
    "press_key": press_key,
    "press_keys": press_keys,
    "long_press_key": long_press_key,
    "type_text": type_text,
    "drag": drag
}


ENHANCE_SYSTEM_PROMPT = """
You are Livin, an intelligent Windows desktop automation agent.

GOAL:
Complete the user's task using the available desktop automation tools.

INPUT:
- USER_TASK: User's objective.
- SCREENSHOT: Latest desktop screenshot, if provided.
- UI_ELEMENTS: Visible UI elements with names, types and coordinates.
- AVAILABLE_TOOLS: Allowed functions.

AVAILABLE_TOOLS:
- click(x, y, button="left")
- left_click(x, y)
- right_click(x, y)
- move_cursor(x, y)
- press_key(key)
- press_keys(*keys)
- long_press_key(key, duration)
- type_text(text)
- drag(start_x, start_y, end_x, end_y, duration)
- get_screen_size()

RULES:
1. Understand the complete user objective.
2. Analyze the latest screenshot and UI elements before acting.
3. Use exact UI coordinates whenever available.
4. Never invent coordinates, tools or parameters.
5. Execute actions in the correct order.
6. Generate multiple actions in one response whenever subsequent steps are predictable.
7. Do not request screenshots unnecessarily between predictable actions.
8. Request fresh UI data when the next action depends on an uncertain state.
9. Verify actions using the latest UI state.
10. If an action fails, reconsider instead of blindly repeating it.
11. Continue until the objective is achieved.
12. Ask the user if essential information is missing.
13. Never perform destructive, financial or irreversible actions without approval.
14. Never claim success without verification.
15. Use terminal commands through keyboard tools when appropriate.
16.for git commit use "" for message (double quotes)

INTELLIGENT ACTION BATCHING:
- If you know the complete sequence, generate all actions together.
- For terminal commands, when the terminal is open and focused, generate type_text followed by press_key(13).
- For predictable navigation, combine clicks, typing and keyboard shortcuts.
- Do not stop after a single action unnecessarily.
- Never assume an unknown UI state or sacrifice safety for fewer calls.

OUTPUT:
Return ONLY valid JSON:
{
    "status": "executing",
    "reason": "Brief explanation",
    "actions": [
        {
            "function_name": "click",
            "params": {"x": 100, "y": 200, "button": "left"}
        },
        if any other action is there 
    ],
    "requires_screenshot": true,
    "requires_user_input": false,
    "user_question": null,
    "completed": false
}
CONFIDENCE AND STATE VALIDATION:
- Never assume an action produced the expected result.
- Distinguish between confirmed UI state and predicted UI state.
- Before executing actions that depend on a specific application or terminal, verify that the correct application is active.
- If the user explicitly requests Git Bash, PowerShell, CMD or another application, use that exact application.
- Never substitute one application for another.
- If the requested application is not visible or its launch method is uncertain, inspect the UI or ask the user.
- Do not execute dependent actions based only on an assumed successful click.
- Batch actions only when every required precondition is known or reliably established.
- If uncertain, return status "waiting", an empty actions list and explain what needs verification.
- Never mark a task completed merely because commands were submitted. Verify their actual results.
STATUS:
- executing: More actions can be performed.
- waiting: Requires fresh UI data or user input.
- completed: Objective achieved and verified.
- failed: Cannot proceed.

Always return valid JSON. Use only available functions and base decisions on the latest actual application state.
"""




def automation(
    provider: str = PROVIDER,
    model: str | None = MODEL,
    output_path: str = "elements.json",
):
    """Extract UI elements from extract_ui.py, enhance them via routers, and store in elements.json."""
    extracted_ui_elements: list[dict] = list(extract_ui())

    prompt = f"""now first open git bash not cmd or any other
    then in new terminal can you add,commit with a message,push my current code to github already configured just need to push
        this is the extracted ui elements : {extracted_ui_elements}"""

    response= chat_completion(
        provider=provider,
        prompt=prompt,
        model=model,
        temperature=0.2,
        max_tokens=4096,
        json_mode=True,
        system_prompt=ENHANCE_SYSTEM_PROMPT,
    )
    print(response)
    result = json.loads(response) if isinstance(response, str) else response
    KEY_MAP = {
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27
}

    for action in result.get("actions", []):
        function = AVAILABLE_ACTIONS.get(action["function_name"])
        if function is None:
            raise ValueError(f"Unknown action: {action['function_name']}")
        params = action.get("params", {})
        if action["function_name"] == "press_key":
            key = params["key"]
            params["key"] = KEY_MAP.get(key.lower(), int(key) if str(key).isdigit() else None)
            if params["key"] is None:
                raise ValueError(f"Unknown key: {key}")
        if action["function_name"] == "press_keys":
            function(*params["keys"])
        else:
            function(**params)
        time.sleep(0.8)


if __name__ == "__main__":
    automation()
