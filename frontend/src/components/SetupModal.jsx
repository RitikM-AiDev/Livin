import React, { useState } from "react";
import { KeyRound, ShieldCheck, ShieldOff } from "lucide-react";

export default function SetupModal({
  open,
  provider,
  needsKey,
  needsPermission,
  onSaveKey,
  onSetPermission,
}) {
  const [selectedProvider, setSelectedProvider] = useState(provider || "gemini");
  const [apiKey, setApiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  const showKeyStep = needsKey;

  const handleSaveKey = async (e) => {
    e.preventDefault();
    if (!apiKey.trim()) {
      setError("Please enter your API key.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await onSaveKey(selectedProvider, apiKey.trim());
      setApiKey("");
    } catch (err) {
      setError(err.message || "Failed to save API key.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(5, 7, 14, 0.82)",
        backdropFilter: "blur(8px)",
        display: "grid",
        placeItems: "center",
        zIndex: 100,
        padding: 20,
      }}
    >
      <div
        style={{
          width: "min(440px, 100%)",
          background: "var(--bg-surface)",
          border: "1px solid var(--border-strong)",
          borderRadius: 18,
          padding: 24,
          boxShadow: "var(--shadow-lg)",
          display: "flex",
          flexDirection: "column",
          gap: 16,
        }}
      >
        {showKeyStep ? (
          <form onSubmit={handleSaveKey} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <KeyRound size={20} style={{ color: "var(--accent-2)" }} />
              <h2 style={{ fontSize: 18, fontWeight: 700 }}>Enter API Key</h2>
            </div>
            <p style={{ fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.5 }}>
              Livin stores your API key locally in{" "}
              <code>.livin_data/config.json</code> and reads it from there on every request.
            </p>
            <select
              className="provider-select"
              value={selectedProvider}
              onChange={(e) => setSelectedProvider(e.target.value)}
            >
              <option value="gemini">Gemini</option>
              <option value="groq">Groq</option>
              <option value="openai">OpenAI</option>
              <option value="hf">Hugging Face</option>
              <option value="openrouter">OpenRouter</option>
            </select>
            <input
              type="password"
              placeholder="Paste your API key..."
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              style={{
                width: "100%",
                padding: "10px 12px",
                borderRadius: 10,
                border: "1px solid var(--border-strong)",
                background: "var(--bg-main)",
                fontSize: 13.5,
                outline: "none",
              }}
            />
            {error && <div style={{ color: "var(--danger)", fontSize: 12.5 }}>{error}</div>}
            <button
              type="submit"
              disabled={saving}
              style={{
                padding: "10px 14px",
                borderRadius: 10,
                border: "none",
                background: "linear-gradient(135deg, var(--accent), var(--accent-2))",
                color: "#fff",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {saving ? "Saving..." : "Save API Key & Continue"}
            </button>
          </form>
        ) : (
          needsPermission && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <ShieldCheck size={20} style={{ color: "var(--success)" }} />
                <h2 style={{ fontSize: 18, fontWeight: 700 }}>Screen Reading Permission</h2>
              </div>
              <p style={{ fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.55 }}>
                Livin needs permission to capture and read your screen so it can see UI
                elements and perform tasks. Your consent evidence will be saved in{" "}
                <code>.livin_data/screen_permission.json</code>.
              </p>
              <div style={{ display: "flex", gap: 10 }}>
                <button
                  type="button"
                  onClick={() => onSetPermission(true)}
                  style={{
                    flex: 1,
                    padding: "10px 14px",
                    borderRadius: 10,
                    border: "none",
                    background: "var(--success)",
                    color: "#052e16",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Allow Screen Reading
                </button>
                <button
                  type="button"
                  onClick={() => onSetPermission(false)}
                  style={{
                    padding: "10px 14px",
                    borderRadius: 10,
                    border: "1px solid var(--border-strong)",
                    background: "transparent",
                    color: "var(--text-secondary)",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    cursor: "pointer",
                  }}
                >
                  <ShieldOff size={14} />
                  <span>Deny</span>
                </button>
              </div>
            </div>
          )
        )}
      </div>
    </div>
  );
}
