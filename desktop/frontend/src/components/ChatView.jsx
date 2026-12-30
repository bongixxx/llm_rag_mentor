import React, { useEffect, useRef, useState } from "react";
import {
  BrandLogo,
  IconArrowUp,
  IconArrowUpRight,
  IconBook,
  IconBookmark,
  IconChart,
  IconCopy,
  IconList,
  IconSync,
  IconThumbDown,
  IconThumbUp,
} from "./Icons";
import { MarkdownBody } from "./MarkdownBody";

const STARTERS = [
  {
    icon: "list",
    text: "Сколько длится лабораторная работа 1 и каков её результат?",
  },
  {
    icon: "chart",
    text: "Какие расход и давление соответствуют нормальному сценарию УН-2?",
  },
  {
    icon: "book",
    text: "Что должен сделать наблюдатель при обнаружении отклонения?",
  },
];

const REASONS = [
  "Неполный ответ",
  "Ошибка в ответе",
  "Неверный источник",
  "Нет ответа, хотя должен быть",
];

function StarterIcon({ kind }) {
  if (kind === "list") return <IconList size={17} />;
  if (kind === "chart") return <IconChart size={17} />;
  return <IconBook size={17} />;
}

export function ChatView({
  messages,
  courses,
  selectedCourses,
  onToggleCourse,
  onSyncCourse,
  syncingCourseId,
  onSend,
  sending,
  error,
  onOpenSource,
  onFeedback,
  onToggleBookmark,
  isTeacher = false,
  offlineMode = false,
}) {
  const [draft, setDraft] = useState("");
  const [feedbackOpenFor, setFeedbackOpenFor] = useState(null);
  const [feedbackReason, setFeedbackReason] = useState("");
  const [feedbackCustom, setFeedbackCustom] = useState("");
  const [copiedId, setCopiedId] = useState(null);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, sending]);

  function submit(text) {
    const q = (text ?? draft).trim();
    if (!q || sending) return;
    setDraft("");
    onSend(q);
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  function copyText(msg) {
    navigator.clipboard?.writeText(msg.content || "").catch(() => {});
    setCopiedId(msg.id);
    setTimeout(() => setCopiedId((prev) => (prev === msg.id ? null : prev)), 1400);
  }

  async function submitNegativeFeedback(msgId) {
    const reason = (feedbackCustom.trim() || feedbackReason || "").trim();
    await onFeedback(msgId, -1, reason || null);
    setFeedbackOpenFor(null);
    setFeedbackReason("");
    setFeedbackCustom("");
  }

  const isEmpty = messages.length === 0;
  const availableCourses = courses.filter((c) => c.has_local_index);
  const unsyncedCourses = courses.filter((c) => !c.has_local_index && c.has_index_bundle);

  if (isEmpty) {
    return (
      <div className="chat-col">
        <div className="chat-welcome">
          <div className="welcome-inner">
            <BrandLogo size={64} />
            <h1 className="welcome-title">Что разберём сегодня?</h1>
            <p className="welcome-sub">
              Задай вопрос по курсу, и я покажу, где найти ответ в методических материалах.
            </p>

            {error && <div className="error-banner" style={{ width: "100%" }}>{error}</div>}

            {!isTeacher && !offlineMode && courses.length === 0 && (
              <div className="info-banner" style={{ width: "100%" }}>
                Вы пока не записаны ни на один курс. Обратитесь к преподавателю.
              </div>
            )}

            {courses.length > 0 && (
              <div className="course-chips-bar">
                <span className="course-chip-label">Курсы для этого чата:</span>
                {availableCourses.map((c) => {
                  const sel = selectedCourses.includes(c.id);
                  return (
                    <React.Fragment key={c.id}>
                      <button
                        type="button"
                        className={`chip ${sel ? "selected" : ""}`}
                        onClick={() => onToggleCourse(c.id)}
                      >
                        {c.title}
                      </button>
                      {c.update_available && (
                        <button
                          type="button"
                          className="chip"
                          onClick={() => onSyncCourse(c.id)}
                          disabled={syncingCourseId === c.id}
                          title="На сервере появилась новая версия индекса курса"
                        >
                          <IconSync size={13} />
                          {syncingCourseId === c.id ? "Обновление..." : "Обновить"}
                        </button>
                      )}
                    </React.Fragment>
                  );
                })}
                {unsyncedCourses.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className="chip"
                    onClick={() => onSyncCourse(c.id)}
                    disabled={syncingCourseId === c.id}
                    title="Скачать готовый индекс курса с сервера"
                  >
                    <IconSync size={13} />
                    {syncingCourseId === c.id ? "Скачивание..." : `Скачать: ${c.title}`}
                  </button>
                ))}
              </div>
            )}

            <div className="composer-box">
              <textarea
                rows={1}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Задайте вопрос по курсу..."
              />
              <button
                type="button"
                className="send-btn"
                disabled={!draft.trim() || sending}
                onClick={() => submit()}
                title="Отправить"
              >
                <IconArrowUp size={18} />
              </button>
            </div>

            <div className="starter-section">
              <div className="starter-label">Можно начать с этих вопросов</div>
              <div className="starter-grid">
                {STARTERS.map((s, i) => (
                  <button
                    key={i}
                    type="button"
                    className="starter-card"
                    disabled={sending}
                    onClick={() => submit(s.text)}
                  >
                    <div className="starter-card-top">
                      <span className="starter-icon-box"><StarterIcon kind={s.icon} /></span>
                      <IconArrowUpRight size={15} />
                    </div>
                    <div className="starter-text">{s.text}</div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="chat-col">
      <div className="chat-messages">
        <div className="chat-messages-inner">
          {error && <div className="error-banner">{error}</div>}

          {messages.map((m) => {
            if (m.role === "user") {
              return (
                <div className="msg-user-wrap" key={m.id}>
                  <div className="msg-user-bubble">{m.content}</div>
                </div>
              );
            }

            const detailSources = m.meta?.sources_detail || [];
            const evidence = m.meta?.evidence || m._evidence || [];
            const answerBody = m.content.split("\n\nИсточник:")[0];

            return (
              <div className="msg-assistant" key={m.id}>
                <div className="assistant-head">
                  <BrandLogo size={22} />
                  <span>ИИ-наставник</span>
                  {m.status === "not_found" && (
                    <span className="status-badge not_found">Нет в материалах</span>
                  )}
                  {m.status === "partial" && (
                    <span className="status-badge partial">Частичный ответ</span>
                  )}
                </div>

                <MarkdownBody text={answerBody} />

                {detailSources.length > 0 && (
                  <div className="sources-row">
                    {detailSources.map((src, idx) => (
                      <button
                        key={idx}
                        type="button"
                        className="source-pill"
                        onClick={() => onOpenSource(src, evidence)}
                      >
                        <IconBook size={15} />
                        <span>{src.pretty || src.ref}</span>
                        <IconArrowUpRight size={14} />
                      </button>
                    ))}
                  </div>
                )}

                <div className="actions-row">
                  <button
                    type="button"
                    className={`act-btn ${m.feedback === 1 ? "active-ok" : ""}`}
                    title="Хороший ответ"
                    onClick={() => {
                      setFeedbackOpenFor(null);
                      onFeedback(m.id, 1, null);
                    }}
                  >
                    <IconThumbUp size={15} filled={m.feedback === 1} />
                  </button>
                  <button
                    type="button"
                    className={`act-btn ${m.feedback === -1 ? "active-bad" : ""}`}
                    title="Есть замечание"
                    onClick={() =>
                      setFeedbackOpenFor((prev) => (prev === m.id ? null : m.id))
                    }
                  >
                    <IconThumbDown size={15} filled={m.feedback === -1} />
                  </button>
                  <button
                    type="button"
                    className={`act-btn ${copiedId === m.id ? "active-ok" : ""}`}
                    title="Копировать ответ"
                    onClick={() => copyText(m)}
                  >
                    <IconCopy size={15} />
                  </button>
                  <button
                    type="button"
                    className={`act-btn ${m.bookmarked ? "active" : ""}`}
                    title={m.bookmarked ? "Убрать из избранного" : "Сохранить в избранное"}
                    onClick={() => onToggleBookmark(m)}
                  >
                    <IconBookmark size={15} filled={Boolean(m.bookmarked)} />
                  </button>
                  {m.feedback === 1 && (
                    <span className="feedback-note" style={{ marginLeft: 6 }}>
                      Спасибо за оценку
                    </span>
                  )}
                  {m.feedback === -1 && feedbackOpenFor !== m.id && (
                    <span className="muted" style={{ fontSize: 12, marginLeft: 6 }}>
                      Отзыв сохранён{m.feedback_reason ? `: ${m.feedback_reason}` : ""}
                    </span>
                  )}
                </div>

                {feedbackOpenFor === m.id && (
                  <div className="feedback-panel">
                    <div className="feedback-panel-title">Что можно улучшить?</div>
                    <div className="reason-chips">
                      {REASONS.map((r) => (
                        <button
                          key={r}
                          type="button"
                          className={`reason-chip ${feedbackReason === r ? "selected" : ""}`}
                          onClick={() => setFeedbackReason(r === feedbackReason ? "" : r)}
                        >
                          {r}
                        </button>
                      ))}
                    </div>
                    <input
                      className="input"
                      value={feedbackCustom}
                      onChange={(e) => setFeedbackCustom(e.target.value)}
                      placeholder="Свой комментарий (необязательно)"
                    />
                    <div className="row-gap">
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => submitNegativeFeedback(m.id)}
                      >
                        Отправить отзыв
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setFeedbackOpenFor(null)}
                      >
                        Отмена
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}

          {sending && (
            <div className="msg-assistant">
              <div className="assistant-head">
                <BrandLogo size={22} />
                <span>ИИ-наставник</span>
              </div>
              <div className="muted">Ищу ответ в материалах курса…</div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      <div className="chat-composer-dock">
        <div className="chat-composer-inner">
          <div className="composer-box">
            <textarea
              rows={1}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Задайте вопрос по курсу..."
            />
            <button
              type="button"
              className="send-btn"
              disabled={!draft.trim() || sending}
              onClick={() => submit()}
              title="Отправить"
            >
              <IconArrowUp size={18} />
            </button>
          </div>
          <div className="composer-footnote">
            Ответы основаны исключительно на загруженных материалах курса
          </div>
        </div>
      </div>
    </div>
  );
}
