import React, { useState } from "react";
import {
  Check,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";

function groupConversations(conversations) {
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const yesterdayStart = todayStart - 86400000;

  const groups = { Today: [], Yesterday: [], Previous: [] };
  for (const convo of conversations) {
    const ts = convo.updatedAt ? new Date(convo.updatedAt).getTime() : 0;
    if (ts >= todayStart) groups.Today.push(convo);
    else if (ts >= yesterdayStart) groups.Yesterday.push(convo);
    else groups.Previous.push(convo);
  }
  return Object.entries(groups).filter(([, list]) => list.length > 0);
}

export default function Sidebar({
  collapsed,
  conversations,
  activeId,
  onSelect,
  onNewChat,
  onRename,
  onDelete,
  backendOnline,
  activeProvider,
  isRunning,
}) {
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState("");

  const filtered = conversations.filter((c) =>
    (c.title || "").toLowerCase().includes(search.trim().toLowerCase())
  );
  const grouped = groupConversations(filtered);

  const startRename = (e, convo) => {
    e.stopPropagation();
    setEditingId(convo.id);
    setEditTitle(convo.title || "");
  };

  const commitRename = async (convoId) => {
    const trimmed = editTitle.trim();
    setEditingId(null);
    if (trimmed) {
      await onRename(convoId, trimmed);
    }
  };

  return (
    <aside className={`sidebar ${collapsed ? "collapsed" : ""}`}>
      <div className="sidebar-header">
        <div className="brand">
          <div className="brand-orb">
            <Sparkles size={15} />
          </div>
          <span>Livin Agent</span>
        </div>
      </div>

      <button className="new-chat-btn" onClick={onNewChat} type="button">
        <Plus size={16} />
        <span>New chat</span>
      </button>

      <div className="search-box">
        <Search size={14} />
        <input
          type="text"
          placeholder="Search conversations..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <div className="convo-list">
        {grouped.length === 0 ? (
          <div className="sidebar-empty">
            {search ? "No matching chats" : "No conversations yet.\nStart a new task!"}
          </div>
        ) : (
          grouped.map(([label, items]) => (
            <div key={label}>
              <div className="convo-group-label">{label}</div>
              {items.map((convo) => {
                const isEditing = editingId === convo.id;
                return (
                  <div
                    key={convo.id}
                    className={`convo-item ${activeId === convo.id ? "active" : ""}`}
                    onClick={() => !isEditing && onSelect(convo.id)}
                  >
                    <MessageSquare size={14} style={{ flexShrink: 0, opacity: 0.7 }} />
                    {isEditing ? (
                      <>
                        <input
                          autoFocus
                          className="convo-rename-input"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          onClick={(e) => e.stopPropagation()}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") commitRename(convo.id);
                            if (e.key === "Escape") setEditingId(null);
                          }}
                        />
                        <button
                          type="button"
                          className="icon-btn sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            commitRename(convo.id);
                          }}
                        >
                          <Check size={13} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            setEditingId(null);
                          }}
                        >
                          <X size={13} />
                        </button>
                      </>
                    ) : (
                      <>
                        <span className="convo-title">{convo.title || "New chat"}</span>
                        <div className="convo-actions">
                          <button
                            type="button"
                            className="icon-btn sm"
                            title="Rename"
                            onClick={(e) => startRename(e, convo)}
                          >
                            <Pencil size={12} />
                          </button>
                          <button
                            type="button"
                            className="icon-btn sm danger"
                            title="Delete"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDelete(convo.id);
                            }}
                          >
                            <Trash2 size={12} />
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                );
              })}
            </div>
          ))
        )}
      </div>

      <div className="sidebar-footer">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span
            className={`status-dot ${
              !backendOnline ? "offline" : isRunning ? "running" : ""
            }`}
          />
          <span>
            {!backendOnline
              ? "Backend offline"
              : isRunning
              ? "Automating..."
              : "Ready"}
          </span>
        </div>
        <span style={{ color: "var(--text-muted)", textTransform: "uppercase", fontSize: 11 }}>
          {activeProvider}
        </span>
      </div>
    </aside>
  );
}
