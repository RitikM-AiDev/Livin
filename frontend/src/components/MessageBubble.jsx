import React, { useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Sparkles,
} from "lucide-react";

function formatAction(action) {
  if (!action) return "";
  if (action.error) return `${action.function_name || "action"}: ${action.error}`;
  const fn = action.function_name || "action";
  const p = action.params || {};
  if (p.x !== undefined && p.y !== undefined) {
    return `${fn}(${p.x}, ${p.y})`;
  }
  if (p.text !== undefined) {
    const short = p.text.length > 26 ? p.text.slice(0, 26) + "..." : p.text;
    return `${fn}("${short}")`;
  }
  if (p.keys !== undefined) {
    return `${fn}(${JSON.stringify(p.keys)})`;
  }
  if (p.key !== undefined) {
    return `${fn}(${p.key})`;
  }
  if (p.direction !== undefined) {
    return `${fn}(${p.direction}, ${p.amount ?? 500})`;
  }
  return `${fn}()`;
}

export default function MessageBubble({ message }) {
  const [showCycles, setShowCycles] = useState(message.status === "running");
  const [copied, setCopied] = useState(false);

  if (message.role === "user") {
    return (
      <div className="msg-row user">
        <div className="user-bubble">{message.content}</div>
      </div>
    );
  }

  const cycles = message.cycles || [];
  const lastEvidence = [...cycles].reverse().find((c) => c.verificationEvidence)?.verificationEvidence;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content || "");
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="msg-row assistant">
      <div className="assistant-avatar">
        <Sparkles size={15} />
      </div>
      <div className="assistant-body">
        <div className="assistant-meta">
          <span className="assistant-name">Livin</span>
          {message.provider && (
            <span style={{ textTransform: "uppercase", fontSize: 11 }}>
              {message.provider}
            </span>
          )}
          {message.status && (
            <span className={`status-chip ${message.status}`}>
              {message.status.replace("_", " ")}
            </span>
          )}
        </div>

        {message.status === "completed" ? (
          <div className="final-answer-box">
            <div className="final-answer-header">
              <CheckCircle2 size={16} />
              <span>Final Answer</span>
            </div>
            <div className="final-answer-text">
              {message.content || lastEvidence || "Task completed and verified."}
            </div>
            {lastEvidence && lastEvidence !== message.content && (
              <div className="final-answer-evidence">
                <strong>Verified:</strong> {lastEvidence}
              </div>
            )}
          </div>
        ) : (
          <div className="assistant-content">{message.content || "Working on it..."}</div>
        )}

        {cycles.length > 0 && (
          <div className="cycles-card">
            <button
              type="button"
              className="cycles-toggle"
              onClick={() => setShowCycles((s) => !s)}
            >
              <span>
                Execution trace ({cycles.length} {cycles.length === 1 ? "cycle" : "cycles"})
              </span>
              {showCycles ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
            </button>

            {showCycles && (
              <div className="cycles-list">
                {cycles.map((c) => (
                  <div key={c.cycle} className="cycle-row">
                    <div className="cycle-head">
                      <span>
                        Cycle {c.cycle}
                        {c.maxCycles ? ` / ${c.maxCycles}` : ""}
                      </span>
                      <span className={`status-chip ${c.status || "running"}`}>
                        {c.status || "running"}
                      </span>
                    </div>
                    {c.reason && <div className="cycle-reason">{c.reason}</div>}
                    {c.actions && c.actions.length > 0 && (
                      <div className="action-tags">
                        {c.actions.map((act, idx) => (
                          <span
                            key={idx}
                            className={`action-tag ${act?.error ? "error" : ""}`}
                          >
                            {formatAction(act)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="msg-footer">
          <button
            type="button"
            className="icon-btn sm"
            title="Copy response"
            onClick={handleCopy}
          >
            {copied ? <Check size={13} /> : <Copy size={13} />}
          </button>
        </div>
      </div>
    </div>
  );
}
