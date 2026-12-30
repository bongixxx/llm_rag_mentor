import React, { useEffect, useState } from "react";
import { api } from "./api";
import { AuthView } from "./components/AuthView";
import { BookmarksView } from "./components/BookmarksView";
import { ChatView } from "./components/ChatView";
import { IconCap } from "./components/Icons";
import { QuizView } from "./components/QuizView";
import { SearchView } from "./components/SearchView";
import { SettingsModal } from "./components/SettingsModal";
import { Sidebar } from "./components/Sidebar";
import { SourceDrawer } from "./components/SourceDrawer";
import { TeacherView } from "./components/TeacherView";

export default function App() {
  const [booting, setBooting] = useState(true);
  const [status, setStatus] = useState(null);
  const [user, setUser] = useState(null);

  const [view, setView] = useState("chat"); // chat | search | bookmarks | quiz | teacher
  const [courses, setCourses] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [selectedCourses, setSelectedCourses] = useState([]);
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState("");
  const [syncingCourseId, setSyncingCourseId] = useState(null);

  const [sourceData, setSourceData] = useState(null);
  const [sourceEvidence, setSourceEvidence] = useState([]);
  const [showSettings, setShowSettings] = useState(false);

  async function refreshStatus() {
    const st = await api.status();
    setStatus(st);
    setUser(st.user || null);
    return st;
  }

  async function refreshLists() {
    const [cList, sList] = await Promise.all([
      api.listCourses().catch(() => []),
      api.listSessions().catch(() => []),
    ]);
    setCourses(cList);
    setSessions(sList);
    setSelectedCourses((prev) => {
      if (prev.length > 0) return prev;
      return cList.filter((c) => c.has_local_index).map((c) => c.id);
    });
  }

  useEffect(() => {
    refreshStatus()
      .then((st) => {
        if (st.user) return refreshLists();
      })
      .finally(() => setBooting(false));
  }, []);

  async function handleAuthenticated() {
    await refreshStatus();
    await refreshLists();
    setView("chat");
  }

  async function handleLogout() {
    await api.logout();
    setUser(null);
    setSourceData(null);
    setActiveSessionId(null);
    setMessages([]);
    await refreshStatus();
  }

  function handleNewChat() {
    setActiveSessionId(null);
    setMessages([]);
    setChatError("");
    setSourceData(null);
    setView("chat");
    setSelectedCourses(courses.filter((c) => c.has_local_index).map((c) => c.id));
  }

  async function handleSelectSession(sid) {
    setView("chat");
    setChatError("");
    setSourceData(null);
    setActiveSessionId(sid);
    try {
      const data = await api.getSessionMessages(sid);
      setMessages(data.messages || []);
      if (data.session?.course_ids?.length) {
        setSelectedCourses(data.session.course_ids);
      }
    } catch (err) {
      setChatError(err.message);
    }
  }

  async function handleDeleteSession(sid) {
    await api.deleteSession(sid);
    setSessions((prev) => prev.filter((s) => s.id !== sid));
    if (activeSessionId === sid) handleNewChat();
  }

  function handleToggleCourse(cid) {
    setSelectedCourses((prev) =>
      prev.includes(cid) ? prev.filter((x) => x !== cid) : [...prev, cid]
    );
  }

  async function handleSyncCourse(cid) {
    setSyncingCourseId(cid);
    setChatError("");
    try {
      await api.syncCourse(cid);
      await refreshLists();
      await refreshStatus();
      setSelectedCourses((prev) => (prev.includes(cid) ? prev : [...prev, cid]));
    } catch (err) {
      setChatError(err.message);
    } finally {
      setSyncingCourseId(null);
    }
  }

  async function handleSend(question) {
    setChatError("");
    setSending(true);
    const tempUserId = `tmp-${Date.now()}`;
    setMessages((prev) => [...prev, { id: tempUserId, role: "user", content: question }]);

    try {
      const out = await api.ask({
        question,
        session_id: activeSessionId,
        course_ids: selectedCourses.length ? selectedCourses : null,
      });
      setActiveSessionId(out.session_id);
      const data = await api.getSessionMessages(out.session_id);
      const enriched = (data.messages || []).map((m) =>
        m.id === out.message_id ? { ...m, _evidence: out.result?.evidence || [] } : m
      );
      setMessages(enriched);
      setSessions(await api.listSessions());
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempUserId));
      setChatError(err.message || "Не удалось получить ответ.");
    } finally {
      setSending(false);
    }
  }

  async function handleOpenSource(src, evidence = []) {
    try {
      const data = await api.getSource({
        chunkId: src.chunk_id || "",
        courseId: src.course_id || "",
        docId: src.doc_id || "",
      });
      setSourceData(data);
      setSourceEvidence(evidence || []);
    } catch (err) {
      setChatError(err.message);
    }
  }

  async function handleFeedback(msgId, rating, reason) {
    try {
      await api.sendFeedback({ message_id: msgId, rating, reason });
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId ? { ...m, feedback: rating, feedback_reason: reason || null } : m
        )
      );
    } catch (err) {
      setChatError(err.message);
    }
  }

  async function handleToggleBookmark(msg) {
    if (msg.bookmarked) {
      await api.removeBookmark(msg.id);
      setMessages((prev) =>
        prev.map((m) => (m.id === msg.id ? { ...m, bookmarked: false } : m))
      );
    } else {
      await api.addBookmark(msg.id, "");
      setMessages((prev) =>
        prev.map((m) => (m.id === msg.id ? { ...m, bookmarked: true } : m))
      );
    }
  }

  if (booting) {
    return (
      <div className="auth-screen">
        <div className="muted">Загрузка «Аргумент»…</div>
      </div>
    );
  }

  if (!user) {
    return (
      <AuthView
        defaultServerUrl={status?.server_url}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  const headerTitle =
    view === "chat"
      ? selectedCourses.length === 1
        ? courses.find((c) => c.id === selectedCourses[0])?.title || "ИИ-наставник"
        : "ИИ-наставник по курсу"
      : view === "search"
        ? "Поиск"
        : view === "bookmarks"
          ? "Избранное"
          : view === "quiz"
            ? "Самопроверка"
            : "Кабинет преподавателя";

  return (
    <div className="app-shell">
      <Sidebar
        view={view}
        onNavigate={(v) => { setView(v); setChatError(""); }}
        onNewChat={handleNewChat}
        sessions={sessions}
        activeSessionId={activeSessionId}
        onSelectSession={handleSelectSession}
        onDeleteSession={handleDeleteSession}
        user={user}
        status={status}
        onOpenSettings={() => setShowSettings(true)}
        onLogout={handleLogout}
      />

      <main className="main-area">
        <header className="top-header">
          <div className="top-header-left">
            <IconCap size={22} />
            <span className="top-title">{headerTitle}</span>
          </div>
          {view === "chat" && selectedCourses.length > 0 && (
            <div className="header-pills">
              {selectedCourses.map((cid) => {
                const c = courses.find((x) => x.id === cid);
                return (
                  <span className="course-pill" key={cid}>
                    {c?.title || cid}
                  </span>
                );
              })}
            </div>
          )}
        </header>

        <div className="workspace-split">
          {view === "chat" && (
            <ChatView
              messages={messages}
              courses={courses}
              selectedCourses={selectedCourses}
              onToggleCourse={handleToggleCourse}
              onSyncCourse={handleSyncCourse}
              syncingCourseId={syncingCourseId}
              onSend={handleSend}
              sending={sending}
              error={chatError}
              onOpenSource={handleOpenSource}
              onFeedback={handleFeedback}
              onToggleBookmark={handleToggleBookmark}
              isTeacher={user?.role === "teacher"}
              offlineMode={Boolean(status?.offline_mode)}
            />
          )}

          {view === "search" && (
            <SearchView
              onOpenSession={handleSelectSession}
              onOpenSource={(d) => handleOpenSource(d, [])}
            />
          )}

          {view === "bookmarks" && (
            <BookmarksView onOpenSession={handleSelectSession} />
          )}

          {view === "quiz" && (
            <QuizView courses={courses} offlineMode={Boolean(status?.offline_mode)} />
          )}

          {view === "teacher" && (
            <TeacherView courses={courses} onCoursesChanged={refreshLists} />
          )}

          {sourceData && (
            <SourceDrawer
              sourceData={sourceData}
              evidence={sourceEvidence}
              onClose={() => setSourceData(null)}
            />
          )}
        </div>
      </main>

      {showSettings && (
        <SettingsModal
          settings={status?.settings}
          onClose={() => setShowSettings(false)}
          onSaved={() => refreshStatus()}
        />
      )}
    </div>
  );
}
