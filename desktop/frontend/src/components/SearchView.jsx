import React, { useState } from "react";
import { api } from "../api";
import { IconBook, IconChat, IconSearch } from "./Icons";

function renderSnippet(snippet) {
  if (!snippet) return null;
  const parts = snippet.split(/(<mark>.*?<\/mark>)/g);
  return parts.map((p, i) =>
    p.startsWith("<mark>") && p.endsWith("</mark>") ? (
      <mark key={i}>{p.slice(6, -7)}</mark>
    ) : (
      <React.Fragment key={i}>{p}</React.Fragment>
    )
  );
}

export function SearchView({ onOpenSession, onOpenSource }) {
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState("all");
  const [hybrid, setHybrid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");

  async function runSearch(e) {
    e?.preventDefault();
    const q = query.trim();
    if (!q) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.search(q, scope, [], hybrid);
      setResults(res);
    } catch (err) {
      setError(err.message || "Ошибка поиска.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="view-scroll">
      <div className="page-inner">
        <h1 className="page-heading">Поиск</h1>
        <p className="page-sub">Найди сообщение в своих чатах или фрагмент материалов курса.</p>

        <form className="search-bar" onSubmit={runSearch}>
          <input
            className="input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Например: отклонение, расход, срок..."
            autoFocus
          />
          <button type="submit" className="btn btn-primary" disabled={busy || !query.trim()}>
            <IconSearch size={16} />
            {busy ? "Поиск..." : "Найти"}
          </button>
        </form>

        <div className="row-between" style={{ marginBottom: 18, flexWrap: "wrap" }}>
          <div className="tabs" style={{ marginBottom: 0 }}>
            {[
              { id: "all", label: "Все" },
              { id: "chats", label: "Мои чаты" },
              { id: "docs", label: "Лекции и материалы" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                className={`tab-btn ${scope === t.id ? "active" : ""}`}
                onClick={() => setScope(t.id)}
              >
                {t.label}
              </button>
            ))}
          </div>

          <label className="row-gap muted" style={{ fontSize: 13, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={hybrid}
              onChange={(e) => setHybrid(e.target.checked)}
            />
            Смысловой поиск (LM Studio)
          </label>
        </div>

        {error && <div className="error-banner">{error}</div>}

        {results && (
          <>
            {results.chats.length === 0 && results.docs.length === 0 && (
              <div className="empty-state">По запросу «{results.query}» ничего не найдено.</div>
            )}

            {results.chats.length > 0 && (
              <section style={{ marginBottom: 22 }}>
                <div className="starter-label">Мои чаты ({results.chats.length})</div>
                {results.chats.map((m) => (
                  <div
                    key={m.id}
                    className="card card-hover"
                    onClick={() => onOpenSession(m.session_id)}
                  >
                    <div className="row-gap" style={{ marginBottom: 6 }}>
                      <IconChat size={15} />
                      <strong>{m.session_title || "Диалог"}</strong>
                      <span className="status-badge">
                        {m.role === "user" ? "Вопрос" : "Ответ"}
                      </span>
                    </div>
                    <div className="search-snippet muted" style={{ fontSize: 13.5 }}>
                      {renderSnippet(m.snippet)}
                    </div>
                  </div>
                ))}
              </section>
            )}

            {results.docs.length > 0 && (
              <section>
                <div className="starter-label">Материалы курса ({results.docs.length})</div>
                {results.docs.map((d) => (
                  <div
                    key={`${d.course_id}:${d.chunk_id}`}
                    className="card card-hover"
                    onClick={() => onOpenSource(d, [])}
                  >
                    <div className="row-between" style={{ marginBottom: 6 }}>
                      <div className="row-gap">
                        <IconBook size={15} />
                        <strong>{d.pretty}</strong>
                      </div>
                      <span className="course-pill">{d.course_id}</span>
                    </div>
                    <div className="muted" style={{ fontSize: 13.5 }}>
                      {d.snippet}…
                    </div>
                  </div>
                ))}
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
