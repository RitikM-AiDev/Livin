import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Bluetooth,
  Code2,
  Mail,
  MessageCircle,
  Monitor,
  PanelLeft,
  Sparkles,
  Square,
} from "lucide-react";
import Sidebar from "./components/Sidebar.jsx";
import MessageBubble from "./components/MessageBubble.jsx";
import ScreenPreview from "./components/ScreenPreview.jsx";
import SetupModal from "./components/SetupModal.jsx";

const STARTERS = [
  {
    icon: Mail,
    title: "Send an email",
    desc: "Open Chrome, go to Gmail, and send a complete email with subject and body",
    prompt: "Open Chrome, go to Gmail, and send an email to ritik.aidev@gmail.com saying I will attend the meeting at 8pm.",
  },
  {
    icon: Bluetooth,
    title: "Connect Bluetooth",
    desc: "Check paired devices first and connect directly, or pair a new device",
    prompt: "Open Bluetooth settings, check if my headphones are already paired, and connect to them.",
  },
  {
    icon: Code2,
    title: "Solve coding question",
    desc: "Read user input, copy code, and paste cleanly without typing",
    prompt: "Solve the coding question currently visible on my screen.",
  },
  {
    icon: MessageCircle,
    title: "Message on WhatsApp",
    desc: "Check the taskbar first and send a message or file cleanly",
    prompt: "Open WhatsApp and send a quick hello message.",
  },
];

const PROVIDER_LABELS = {
  gemini: "Gemini",
  ollama: "Ollama (Local)",
  groq: "Groq",
  openai: "OpenAI",
  hf: "Hugging Face",
  openrouter: "OpenRouter",
};

export default function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [screenOpen, setScreenOpen] = useState(false);
  const [screenTick, setScreenTick] = useState(0);

  const [backendOnline, setBackendOnline] = useState(true);
  const [providers, setProviders] = useState([]);
  const [provider, setProvider] = useState("gemini");
  const [modelOverride, setModelOverride] = useState("");
  const [maxCycles, setMaxCycles] = useState(100);

  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [activeRunId, setActiveRunId] = useState(null);
  const [runningCycle, setRunningCycle] = useState(null);
  const [setupState, setSetupState] = useState({
    loaded: false,
    needsKey: false,
    needsSerperKey: false,
    needsPermission: false,
  });

  const scrollRef = useRef(null);
  const textareaRef = useRef(null);
  const sseRef = useRef(null);

  const loadConversations = useCallback(async () => {
    try {
      const res = await fetch("/api/conversations");
      if (!res.ok) throw new Error();
      const data = await res.json();
      setConversations(data.conversations || []);
      setBackendOnline(true);
    } catch {
      setBackendOnline(false);
    }
  }, []);

  const loadProviders = useCallback(async () => {
    try {
      const res = await fetch("/api/providers");
      if (!res.ok) return;
      const data = await res.json();
      setProviders(data.providers || []);
      if (data.defaultProvider) setProvider(data.defaultProvider);
    } catch {
      // handled by backendOnline
    }
  }, []);

  const loadSetup = useCallback(async () => {
    try {
      const res = await fetch("/api/setup");
      if (!res.ok) return;
      const data = await res.json();
      setSetupState({
        loaded: true,
        needsKey: !data.hasStoredApiKey,
        needsSerperKey: !data.hasSerperKey,
        needsPermission: !data.hasScreenPermission,
      });
    } catch {
      // handled by backendOnline
    }
  }, []);

  const handleSaveApiKey = async (selectedProvider, apiKey) => {
    const res = await fetch("/api/setup/api-key", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: selectedProvider, apiKey }),
    });
    if (!res.ok) throw new Error("Failed to save API key");
    if (selectedProvider !== "serper") setProvider(selectedProvider);
    await loadProviders();
    await loadSetup();
  };

  const handleSetPermission = async (granted) => {
    await fetch("/api/setup/permission", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ granted }),
    });
    await loadSetup();
  };

  useEffect(() => {
    loadProviders();
    loadConversations();
    loadSetup();
    return () => {
      if (sseRef.current) sseRef.current.close();
    };
  }, [loadProviders, loadConversations, loadSetup]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  const selectConversation = async (id) => {
    setActiveId(id);
    try {
      const res = await fetch(`/api/conversations/${id}`);
      if (!res.ok) return;
      const data = await res.json();
      setMessages(data.messages || []);
      if (data.provider) setProvider(data.provider);
      setModelOverride(data.model || "");
    } catch {
      setBackendOnline(false);
    }
  };

  const handleNewChat = () => {
    setActiveId(null);
    setMessages([]);
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.focus();
    }
  };

  const handleRename = async (id, title) => {
    await fetch(`/api/conversations/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    await loadConversations();
  };

  const handleDelete = async (id) => {
    await fetch(`/api/conversations/${id}`, { method: "DELETE" });
    if (activeId === id) {
      handleNewChat();
    }
    await loadConversations();
  };

  const handleStop = async () => {
    if (!activeRunId) return;
    try {
      await fetch(`/api/runs/${activeRunId}/stop`, { method: "POST" });
    } catch {
      // ignore
    }
  };

  const attachEventStream = (runId, assistantMsgId) => {
    if (sseRef.current) sseRef.current.close();
    const es = new EventSource(`/api/runs/${runId}/events`);
    sseRef.current = es;

    es.onmessage = (e) => {
      let ev;
      try {
        ev = JSON.parse(e.data);
      } catch {
        return;
      }

      if (ev.type === "screenshot") {
        setScreenTick((t) => t + 1);
      }

      if (ev.type === "cycle_start") {
        setRunningCycle({ cycle: ev.cycle, max: ev.max_cycles });
      }

      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== assistantMsgId) return m;
          const next = { ...m, cycles: [...(m.cycles || [])] };
          if (ev.type === "cycle_start") {
            next.status = "running";
            next.cycles.push({
              cycle: ev.cycle,
              maxCycles: ev.max_cycles,
              status: "running",
              reason: "",
              actions: [],
              verificationEvidence: null,
            });
          } else if (ev.type === "plan" && next.cycles.length > 0) {
            const cur = { ...next.cycles[next.cycles.length - 1] };
            const res = ev.result || {};
            cur.status = res.status || "executing";
            cur.reason = res.reason || "";
            cur.verificationEvidence = res.verification_evidence || null;
            next.cycles[next.cycles.length - 1] = cur;
            if (cur.reason) next.content = cur.reason;
          } else if (ev.type === "action" && next.cycles.length > 0) {
            const cur = { ...next.cycles[next.cycles.length - 1] };
            cur.actions = [...(cur.actions || []), ev.action];
            next.cycles[next.cycles.length - 1] = cur;
          } else if (ev.type === "action_error" && next.cycles.length > 0) {
            const cur = { ...next.cycles[next.cycles.length - 1] };
            cur.actions = [
              ...(cur.actions || []),
              { function_name: ev.function_name, error: ev.error },
            ];
            next.cycles[next.cycles.length - 1] = cur;
          } else if (ev.type === "waiting" && next.cycles.length > 0) {
            const cur = { ...next.cycles[next.cycles.length - 1] };
            cur.status = "waiting";
            cur.reason = ev.message || "Waiting for screen...";
            next.cycles[next.cycles.length - 1] = cur;
            next.content = cur.reason;
          } else if (ev.type === "completed") {
            next.status = "completed";
            next.content = ev.message || ev.reason || "Task completed and verified.";
            if (next.cycles.length > 0) {
              const cur = { ...next.cycles[next.cycles.length - 1] };
              cur.status = "completed";
              cur.verificationEvidence = ev.message || cur.verificationEvidence;
              next.cycles[next.cycles.length - 1] = cur;
            }
          } else if (ev.type === "stopped") {
            next.status = ev.status || "stopped";
            next.content = ev.user_question || ev.message || "Stopped.";
            if (next.cycles.length > 0) {
              const cur = { ...next.cycles[next.cycles.length - 1] };
              if (cur.status === "running") cur.status = next.status;
              next.cycles[next.cycles.length - 1] = cur;
            }
          } else if (ev.type === "done") {
            if (ev.status === "error") {
              next.status = "error";
              next.content = `Error: ${ev.message}`;
            } else if (next.status === "running") {
              next.status = ev.status || "completed";
            }
          }
          return next;
        })
      );

      if (ev.type === "done") {
        es.close();
        sseRef.current = null;
        setActiveRunId(null);
        setRunningCycle(null);
        loadConversations();
      }
    };

    es.onerror = () => {
      es.close();
      sseRef.current = null;
      setActiveRunId(null);
      setRunningCycle(null);
      loadConversations();
    };
  };

  const handleSend = async (overrideText) => {
    const content = (overrideText ?? input).trim();
    if (!content || activeRunId) return;

    setInput("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";

    let targetId = activeId;
    if (!targetId) {
      const createRes = await fetch("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider, model: modelOverride || null }),
      });
      if (!createRes.ok) {
        setBackendOnline(false);
        return;
      }
      const created = await createRes.json();
      targetId = created.id;
      setActiveId(targetId);
    }

    const res = await fetch(`/api/conversations/${targetId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        content,
        provider,
        model: modelOverride || null,
        maxCycles,
      }),
    });

    if (!res.ok) {
      setBackendOnline(false);
      return;
    }

    const data = await res.json();
    setMessages((prev) => [...prev, data.userMessage, data.assistantMessage]);
    setActiveRunId(data.runId);
    setRunningCycle({ cycle: 1, max: maxCycles });
    loadConversations();
    attachEventStream(data.runId, data.assistantMessage.id);
  };

  const handleTextareaChange = (e) => {
    setInput(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`;
  };

  const isRunning = Boolean(activeRunId);

  return (
    <div className="app-shell">
      <Sidebar
        collapsed={sidebarCollapsed}
        conversations={conversations}
        activeId={activeId}
        onSelect={selectConversation}
        onNewChat={handleNewChat}
        onRename={handleRename}
        onDelete={handleDelete}
        backendOnline={backendOnline}
        activeProvider={provider}
        isRunning={isRunning}
      />

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn"
              title="Toggle sidebar"
              onClick={() => setSidebarCollapsed((c) => !c)}
            >
              <PanelLeft size={18} />
            </button>

            <select
              className="provider-select"
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            >
              {(providers.length > 0
                ? providers
                : Object.keys(PROVIDER_LABELS).map((id) => ({ id, configured: true }))
              ).map((p) => (
                <option key={p.id} value={p.id}>
                  {PROVIDER_LABELS[p.id] || p.id}
                  {p.configured ? "" : " (no key)"}
                </option>
              ))}
            </select>

            <input
              className="model-input"
              type="text"
              placeholder="Default model"
              value={modelOverride}
              onChange={(e) => setModelOverride(e.target.value)}
            />
          </div>

          <div className="topbar-right">
            {isRunning && runningCycle && (
              <div className="run-badge">
                <span className="status-dot running" />
                <span>
                  Cycle {runningCycle.cycle}/{runningCycle.max}
                </span>
              </div>
            )}
            <button
              type="button"
              className={`pill-btn ${screenOpen ? "active" : ""}`}
              onClick={() => setScreenOpen((o) => !o)}
            >
              <Monitor size={14} />
              <span>Live Screen</span>
            </button>
          </div>
        </header>

        <div className="workspace-body">
          <div className="chat-column">
            <div className="messages-scroll" ref={scrollRef}>
              {messages.length === 0 ? (
                <div className="empty-state">
                  <div className="empty-orb">
                    <Sparkles size={28} />
                  </div>
                  <h1>What should Livin do?</h1>
                  <p>
                    Give any Windows desktop task—open apps from the taskbar, browse in
                    Chrome, send emails, connect Bluetooth, or solve coding prompts—with
                    live step-by-step tracking and full conversation history.
                  </p>
                  <div className="suggestions-grid">
                    {STARTERS.map((s) => {
                      const Icon = s.icon;
                      return (
                        <button
                          key={s.title}
                          type="button"
                          className="suggestion-card"
                          onClick={() => handleSend(s.prompt)}
                        >
                          <div className="suggestion-title">
                            <Icon size={15} style={{ color: "var(--accent-2)" }} />
                            <span>{s.title}</span>
                          </div>
                          <div className="suggestion-desc">{s.desc}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : (
                <div className="messages-inner">
                  {messages.map((msg) => (
                    <MessageBubble key={msg.id} message={msg} />
                  ))}
                </div>
              )}
            </div>

            <div className="composer-wrap">
              <div className="composer-box">
                <textarea
                  ref={textareaRef}
                  rows={1}
                  className="composer-textarea"
                  placeholder="Ask Livin to perform a task on your desktop..."
                  value={input}
                  onChange={handleTextareaChange}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                />
                <div className="composer-bar">
                  <div className="composer-left">
                    <span>Max cycles</span>
                    <select
                      className="cycles-select"
                      value={maxCycles}
                      onChange={(e) => setMaxCycles(Number(e.target.value))}
                    >
                      {[10, 25, 50, 100].map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </div>
                  {isRunning ? (
                    <button
                      type="button"
                      className="send-btn stop"
                      title="Stop automation"
                      onClick={handleStop}
                    >
                      <Square size={14} fill="currentColor" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="send-btn"
                      title="Send task"
                      disabled={!input.trim()}
                      onClick={() => handleSend()}
                    >
                      <ArrowUp size={18} />
                    </button>
                  )}
                </div>
              </div>
              <div className="composer-hint">
                History is saved automatically in chat_history.json · Press Enter to send, Shift+Enter for a new line
              </div>
            </div>
          </div>

          <ScreenPreview
            open={screenOpen}
            onClose={() => setScreenOpen(false)}
            isRunning={isRunning}
            tick={screenTick}
          />
        </div>
      </div>

      <SetupModal
        open={
          setupState.loaded &&
          (setupState.needsKey || setupState.needsSerperKey || setupState.needsPermission)
        }
        provider={provider}
        needsKey={setupState.needsKey}
        needsSerperKey={setupState.needsSerperKey}
        needsPermission={setupState.needsPermission}
        onSaveKey={handleSaveApiKey}
        onSetPermission={handleSetPermission}
      />
    </div>
  );
}
