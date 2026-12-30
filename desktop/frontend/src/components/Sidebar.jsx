import React from "react";
import {
  BrandLogo,
  IconChat,
  IconLogout,
  IconPlus,
  IconQuiz,
  IconSearch,
  IconSettings,
  IconStar,
  IconTeacher,
  IconTrash,
} from "./Icons";

function groupSessions(sessions) {
  const now = new Date();
  const todayStr = now.toISOString().slice(0, 10);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const yestStr = yesterday.toISOString().slice(0, 10);

  const groups = { today: [], yesterday: [], earlier: [] };
  for (const s of sessions) {
    const day = (s.updated_at || s.created_at || "").slice(0, 10);
    if (day === todayStr) groups.today.push(s);
    else if (day === yestStr) groups.yesterday.push(s);
    else groups.earlier.push(s);
  }
  return [
    { key: "today", label: "Сегодня", items: groups.today },
    { key: "yesterday", label: "Вчера", items: groups.yesterday },
    { key: "earlier", label: "Ранее", items: groups.earlier },
  ].filter((g) => g.items.length > 0);
}

export function Sidebar({
  view,
  onNavigate,
  onNewChat,
  sessions,
  activeSessionId,
  onSelectSession,
  onDeleteSession,
  user,
  status,
  onOpenSettings,
  onLogout,
}) {
  const groups = groupSessions(sessions);
  const isTeacher = user && user.role === "teacher";

  return (
    <aside className="sidebar">
      <div className="brand">
        <BrandLogo size={28} />
        <span className="brand-name">Аргумент</span>
      </div>

      <button type="button" className="btn-new-chat" onClick={onNewChat}>
        <IconPlus size={18} />
        Новый чат
      </button>

      <nav className="side-nav">
        <button
          type="button"
          className={`nav-item ${view === "search" ? "active" : ""}`}
          onClick={() => onNavigate("search")}
        >
          <IconSearch size={18} />
          Поиск
        </button>
        <button
          type="button"
          className={`nav-item ${view === "bookmarks" ? "active" : ""}`}
          onClick={() => onNavigate("bookmarks")}
        >
          <IconStar size={18} />
          Избранное
        </button>
        <button
          type="button"
          className={`nav-item ${view === "quiz" ? "active" : ""}`}
          onClick={() => onNavigate("quiz")}
        >
          <IconQuiz size={18} />
          Самопроверка
        </button>
        {isTeacher && (
          <button
            type="button"
            className={`nav-item ${view === "teacher" ? "active" : ""}`}
            onClick={() => onNavigate("teacher")}
          >
            <IconTeacher size={18} />
            Кабинет преподавателя
          </button>
        )}
      </nav>

      <div className="history-scroll">
        {groups.map((g) => (
          <div key={g.key}>
            <div className="history-group-label">{g.label}</div>
            {g.items.map((s) => (
              <div
                key={s.id}
                className={`history-item ${view === "chat" && activeSessionId === s.id ? "active" : ""}`}
                onClick={() => onSelectSession(s.id)}
              >
                <IconChat size={15} />
                <span className="history-item-title">{s.title || "Новый диалог"}</span>
                <button
                  type="button"
                  className="history-del"
                  title="Удалить чат"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteSession(s.id);
                  }}
                >
                  <IconTrash size={14} />
                </button>
              </div>
            ))}
          </div>
        ))}
      </div>

      <div className="sidebar-footer">
        <div className="status-dots">
          <span className="status-dot" title="Локальный сервер LM Studio">
            <span className={`dot ${status?.lmstudio_ok ? "ok" : "err"}`} />
            LM Studio
          </span>
          <span className="status-dot" title="Центральный сервер курсов">
            <span className={`dot ${status?.server_ok ? "ok" : ""}`} />
            {status?.offline_mode ? "Офлайн" : "Сервер"}
          </span>
        </div>

        <div className="user-row">
          <div className="user-avatar">
            {(user?.full_name || user?.username || "У")[0].toUpperCase()}
          </div>
          <div className="user-info">
            <div className="user-name">{user?.full_name || user?.username}</div>
            <div className="user-role">
              {status?.offline_mode
                ? "Локальный режим"
                : user?.role === "teacher"
                  ? "Преподаватель"
                  : user?.academic_group
                    ? `Студент · ${user.academic_group}`
                    : "Студент"}
            </div>
          </div>
          <button type="button" className="icon-btn" title="Настройки" onClick={onOpenSettings}>
            <IconSettings size={17} />
          </button>
          <button type="button" className="icon-btn" title="Выйти" onClick={onLogout}>
            <IconLogout size={16} />
          </button>
        </div>
      </div>
    </aside>
  );
}
