"""
Clean orchestrator for Livin Linux (no threading, no locks, one request at a time).

Flow per cycle (up to 1000 cycles):
  1. image = screenshot()
  2. response = send_to_llm(user_query, image, history_chat, tasks_history)
  3. actions = extract_actions(response) -> results = execute_tools(actions)
  4. tasks_history = update_tasks_memory(cycle, user_query, response, results)
  5. Repeat until response["completed"] is True.
"""

import display_fix  # noqa: F401
import time
from io import BytesIO
from PIL import Image
from flow_functions import (
    _screen_change_ratio,
    _screen_fingerprint,
    append_chat_history,
    execute_tools,
    extract_actions,
    get_user_query,
    human_in_loop,
    load_chat_history,
    load_tasks_memory,
    screenshot,
    send_to_llm,
    update_tasks_memory,
    validate_completion,
)
import tools as livin_tools


def run_task(message=None, provider=None, model=None, max_cycles=1000, on_step=None, on_update=None, ask_user=None, stop_event=None):
    user_query = get_user_query(message)
    history_chat = append_chat_history("user", user_query)
    tasks_history = load_tasks_memory()
    current_task_history = []
    executed_any_tool = False
    prev_fp = None
    last_click_norm = None
    last_click_px = None
    repeat_click_count = 0
    loop_warning = ""
    final_message = "Task finished."
    status = "max_cycles"

    for cycle in range(1, max_cycles + 1):
        if stop_event is not None and stop_event.is_set():
            status = "stopped"
            final_message = "Stopped by user."
            break
        # 1. Screenshot + screen change fingerprint
        image = screenshot()
        try:
            curr_fp = _screen_fingerprint(Image.open(BytesIO(image)).convert("RGB"))
            ratio = _screen_change_ratio(prev_fp, curr_fp)
            prev_fp = curr_fp
        except Exception:
            ratio = None
        if ratio is None:
            screen_note = (
                "Initial screenshot (CYCLE 1 — MANDATORY ON LINUX): Return ONLY press_key {'key': 'win'} by itself "
                "so the next screenshot shows all currently running windows/tabs. DO NOT press Win+D in the same step! "
                "On the next screenshot, scan ALL open windows: if the target app appears ANYWHERE, click it directly "
                "and DO NOT press Win+D! Only press Win+D (press_keys ['win', 'd']) if the target app is NOT running. "
                "NEVER click top-right Minimize (—), Maximize (□), Restore (❐), or Close (×) buttons unless explicitly asked!"
            )
        elif ratio < 0.015:
            screen_note = f"Screen barely changed ({ratio:.3f}); previous click/action may have missed the real button."
            if repeat_click_count >= 1:
                loop_warning = (
                    f"LOOP DETECTED: You repeated clicking near {last_click_px} ({repeat_click_count + 1}x) and the screen barely changed! "
                    "STOP clicking that red crosshair! Carefully re-inspect the entire screenshot and cyan 0-1000 grid to locate "
                    "the EXACT target control (e.g., exact Delete button / trash icon / Go to Cart link), scroll if needed, "
                    "or set human_help: true to ask the user what to click."
                )
        else:
            screen_note = f"Screen changed ({ratio:.3f})."
            repeat_click_count = 0

        # Detect if we already sent text/enter so the model never double/triple-sends messages
        sent_texts = [
            (a.get("arguments") or {}).get("text")
            for h in current_task_history
            for a in (h.get("llm_response", {}).get("tools") or h.get("llm_response", {}).get("actions") or [])
            if a.get("function_name") in ("type_text", "paste_text", "copy_to_clipboard", "set_clipboard_text")
        ]
        if sent_texts and not loop_warning:
            loop_warning = (
                "IMPORTANT: You already typed/sent text in an earlier cycle of this task. "
                "Check the chat/sent area ABOVE the input box FIRST — if the message already appears there, "
                "DO NOT type or send it again! Return completed: true with tools: [], requirements_checklist, and verification_evidence."
            )

        use_high_res = bool(ratio is not None and ratio < 0.015) or bool(repeat_click_count >= 1)
        # 2. Send to LLM (retry on 503 / transient server errors using existing memory)
        response = None
        for attempt in range(1, 6):
            try:
                response = send_to_llm(
                    user_query,
                    image,
                    history_chat,
                    current_task_history,
                    provider=provider,
                    model=model,
                    last_click_norm=last_click_norm,
                    screen_note=screen_note,
                    loop_warning=loop_warning,
                    high_res=use_high_res,
                )
                break
            except Exception as exc:
                err_text = str(exc)
                err_low = err_text.lower()
                is_daily_quota = any(
                    tok in err_low
                    for tok in ("perday", "per day", "requestsperday", "daily quota")
                )
                if is_daily_quota:
                    final_message = (
                        "Daily API quota exhausted for this key/model. "
                        "Update GEMINI_API_KEY in .env or switch provider/model, then try again."
                    )
                    status = "error"
                    print(final_message, flush=True)
                    if on_step is not None:
                        on_step("Daily API quota reached.")
                    break
                is_retryable = any(
                    tok in err_low
                    for tok in ("503", "502", "504", "500", "429", "unavailable", "resource_exhausted", "overloaded", "timeout", "connection")
                )
                if not is_retryable or attempt == 5:
                    raise
                wait_s = min(30, 3 * attempt)
                short_code = "429 rate limit" if "429" in err_low else ("503 unavailable" if "503" in err_low else "server error")
                retry_msg = f"Temporary {short_code} — retrying in {wait_s}s ({attempt}/5)..."
                print(retry_msg, flush=True)
                if on_step is not None:
                    on_step(retry_msg)
                if stop_event is not None and stop_event.wait(wait_s):
                    status = "stopped"
                    final_message = "Stopped by user."
                    break
                if stop_event is None:
                    time.sleep(wait_s)
        loop_warning = ""

        if status == "error" or response is None:
            if status != "stopped":
                status = "error"
            break

        if stop_event is not None and stop_event.is_set():
            status = "stopped"
            final_message = "Stopped by user."
            break

        step_text = response.get("current_step") or response.get("reason") or f"Step {cycle}"
        if on_step is not None:
            on_step(step_text)

        # Human-in-the-loop: if LLM asks for help, ask terminal/Telegram, save to tasks_memory.json, and continue
        human_entry = human_in_loop(cycle, user_query, response, ask_user=ask_user)
        if human_entry is not None:
            if stop_event is not None and stop_event.is_set():
                status = "stopped"
                final_message = "Stopped by user."
                break
            tasks_history = load_tasks_memory()
            history_chat = load_chat_history()
            current_task_history.append(human_entry)
            if on_update is not None:
                on_update({
                    "cycle": cycle,
                    "step": f"Asked human: {human_entry['ques_to_human']}",
                    "reason": f"Human replied: {human_entry['human_answer']}",
                    "actions": [],
                    "results": human_entry["tool_results"],
                })
            continue

        # 3. Extract and execute tools one by one
        actions = extract_actions(response)
        results = execute_tools(actions)
        # Only count real task-performing actions (not just win/win+d/move_cursor/wait) toward completion
        for act, res in zip(actions, results):
            if res.get("status") != "success":
                continue
            fname = act.get("function_name")
            aargs = act.get("arguments") or {}
            if fname in ("move_cursor", "wait"):
                continue
            if fname == "press_key" and str(aargs.get("key", "")).lower() in ("win", "91", "super"):
                continue
            if fname == "press_keys" and {str(k).lower() for k in (aargs.get("keys") or [])} <= {"win", "d", "91", "68"}:
                continue
            executed_any_tool = True
        sw, sh = livin_tools.get_screen_size()
        for act in actions:
            aargs = act.get("arguments") or {}
            if act.get("function_name") in ("click", "left_click", "right_click", "double_click", "move_cursor") and "x" in aargs and "y" in aargs:
                px = (int(aargs["x"]), int(aargs["y"]))
                if act.get("function_name") in ("click", "left_click", "double_click"):
                    if last_click_px is not None and abs(px[0] - last_click_px[0]) <= 55 and abs(px[1] - last_click_px[1]) <= 55:
                        repeat_click_count += 1
                    else:
                        repeat_click_count = 0
                    last_click_px = px
                last_click_norm = (round((float(px[0]) / max(1, sw)) * 1000), round((float(px[1]) / max(1, sh)) * 1000))

        # Strict completion check (must execute at least one tool + pass validate_completion)
        is_completed = response.get("completed") is True
        if is_completed:
            if not executed_any_tool:
                is_completed = False
                loop_warning = "Cannot complete before executing any action for this task!"
                results.append({"tool": "completion_guard", "status": "failed", "error": loop_warning})
            else:
                valid, evidence = validate_completion(response)
                if not valid:
                    is_completed = False
                    loop_warning = (
                        f"Completion rejected ({evidence}). DO NOT re-execute or re-send any message/action! "
                        "If it is already visibly done on screen, simply return completed: true with tools: [], "
                        "non-empty note on every requirements_checklist item, and verification_evidence."
                    )
                    results.append({"tool": "completion_guard", "status": "failed", "error": loop_warning})
                else:
                    final_message = response.get("final_message") or evidence

        if on_update is not None:
            on_update({
                "cycle": cycle,
                "step": step_text,
                "reason": response.get("reason") or "",
                "actions": actions,
                "results": results,
            })

        # 4. Update memory/tasks_memory.json and current task history
        tasks_history = update_tasks_memory(cycle, user_query, response, results)
        current_task_history.append({
            "cycle": cycle,
            "user_query": user_query,
            "llm_response": response,
            "tool_results": results,
        })

        # 5. Stop only when genuinely completed
        if is_completed:
            status = "completed"
            break

        # Wait briefly after executing actions so the page/UI fully updates before taking the next screenshot
        if actions and any(r.get("status") == "success" for r in results):
            action_names = {a.get("function_name") for a in actions}
            if action_names & {"run_shortcut", "double_click", "zoom_click", "click", "left_click"}:
                settle_s = 1.1
            elif action_names & {"scroll", "press_key", "press_keys", "paste_text", "type_text"}:
                settle_s = 0.7
            else:
                settle_s = 0.0
            if settle_s > 0:
                if stop_event is not None and stop_event.wait(settle_s):
                    status = "stopped"
                    final_message = "Stopped by user."
                    break
                if stop_event is None:
                    time.sleep(settle_s)

    history_chat = append_chat_history("assistant", final_message)
    return {
        "status": status,
        "message": final_message,
        "user_query": user_query,
    }


if __name__ == "__main__":
    outcome = run_task()
    print(f"\n[{outcome['status'].upper()}] {outcome['message']}")
