import React, { useEffect, useState } from "react";
import { Monitor, RefreshCw, X } from "lucide-react";

export default function ScreenPreview({ open, onClose, isRunning, tick }) {
  const [imgKey, setImgKey] = useState(Date.now());
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!open) return;
    setImgKey(Date.now());
    setFailed(false);
  }, [open, tick]);

  useEffect(() => {
    if (!open || !isRunning) return;
    const id = setInterval(() => {
      setImgKey(Date.now());
      setFailed(false);
    }, 2500);
    return () => clearInterval(id);
  }, [open, isRunning]);

  if (!open) return null;

  return (
    <aside className="screen-drawer">
      <div className="screen-header">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Monitor size={15} />
          <span>Live Screen</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
          <button
            type="button"
            className="icon-btn sm"
            title="Refresh screenshot"
            onClick={() => {
              setImgKey(Date.now());
              setFailed(false);
            }}
          >
            <RefreshCw size={13} />
          </button>
          <button type="button" className="icon-btn sm" onClick={onClose}>
            <X size={14} />
          </button>
        </div>
      </div>
      <div className="screen-body">
        {failed ? (
          <div className="screen-empty">
            No screenshot captured yet.
            <br />
            Run a task to see live desktop captures.
          </div>
        ) : (
          <div className="screen-frame">
            <img
              src={`/api/screenshot?t=${imgKey}`}
              alt="Live desktop capture"
              onError={() => setFailed(true)}
            />
          </div>
        )}
        <div style={{ fontSize: 12, color: "var(--text-muted)", lineHeight: 1.5 }}>
          {isRunning
            ? "Auto-refreshing every 2.5s while the agent is executing."
            : "Showing the latest screenshot saved by Livin."}
        </div>
      </div>
    </aside>
  );
}
