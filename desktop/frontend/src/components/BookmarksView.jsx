import React, { useEffect, useState } from "react";
import { api } from "../api";
import { IconChat, IconTrash } from "./Icons";
import { MarkdownBody } from "./MarkdownBody";

export function BookmarksView({ onOpenSession }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    try {
      setItems(await api.listBookmarks());
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function remove(msgId) {
    await api.removeBookmark(msgId);
    setItems((prev) => prev.filter((x) => x.message_id !== msgId));
  }

  return (
    <div className="view-scroll">
      <div className="page-inner">
        <h1 className="page-heading">Избранное</h1>
        <p className="page-sub">Сохранённые ответы с источниками. Они видны только тебе.</p>

        {error && <div className="error-banner">{error}</div>}
        {loading && <div className="muted">Загрузка...</div>}
        {!loading && items.length === 0 && (
          <div className="empty-state">
            Пока нет сохранённых ответов. Нажмите на иконку закладки под любым ответом наставника.
          </div>
        )}

        {items.map((b) => (
          <div className="card" key={b.bookmark_id}>
            <div className="row-between" style={{ marginBottom: 8 }}>
              <strong style={{ fontSize: 15 }}>{b.question || b.session_title || "Ответ наставника"}</strong>
              <div className="row-gap">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => onOpenSession(b.session_id)}
                >
                  <IconChat size={14} />
                  Открыть в чате
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => remove(b.message_id)}
                  title="Удалить из избранного"
                >
                  <IconTrash size={14} />
                </button>
              </div>
            </div>

            <MarkdownBody text={(b.content || "").split("\n\nИсточник:")[0]} />

            {b.sources?.length > 0 && (
              <div className="muted" style={{ fontSize: 12.5, marginTop: 8 }}>
                Источник: {b.sources.join("; ")}
              </div>
            )}
            {b.note && (
              <div className="course-pill" style={{ marginTop: 8 }}>
                Заметка: {b.note}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
