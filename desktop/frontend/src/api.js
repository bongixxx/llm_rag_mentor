const BASE = "/local";

const FIELD_LABELS = {
  username: "Логин",
  password: "Пароль",
  full_name: "Имя и фамилия",
  academic_group: "Академическая группа",
  invite_code: "Код приглашения",
  teacher_code: "Код преподавателя",
  role: "Роль",
  title: "Название",
  description: "Описание",
  question: "Вопрос",
  options: "Варианты ответа",
  correct_index: "Верный вариант",
  group: "Группа",
  rating: "Оценка",
};

function fieldName(loc) {
  if (!Array.isArray(loc) || !loc.length) return "Поле";
  const last = String(loc[loc.length - 1]);
  return FIELD_LABELS[last] || last;
}

function humanizeDetail(detail, status) {
  if (typeof detail === "string") return detail.trim() || `Ошибка ${status}`;
  if (Array.isArray(detail)) {
    const parts = detail.map((e) => {
      if (typeof e === "string") return e;
      if (e && typeof e === "object") {
        const msg = String(e.msg || "некорректное значение").replace(/^Value error,\s*/i, "");
        return `${fieldName(e.loc)}: ${msg}`;
      }
      return "некорректное значение";
    });
    return parts.length ? `Некорректные данные: ${parts.join("; ")}.` : `Ошибка ${status}`;
  }
  if (detail && typeof detail === "object") {
    return String(detail.message || detail.msg || `Ошибка ${status}`);
  }
  return `Ошибка ${status}`;
}

async function req(method, path, body = undefined, isForm = false) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) {
      opts.body = body;
    } else {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
  }
  let res;
  try {
    res = await fetch(`${BASE}${path}`, opts);
  } catch {
    throw new Error("Локальный сервис приложения недоступен. Перезапустите «Аргумент».");
  }
  if (!res.ok) {
    let msg = `Ошибка ${res.status}: сервис вернул неожиданный ответ.`;
    try {
      const raw = await res.text();
      if (raw) {
        try {
          const data = JSON.parse(raw);
          if (data && data.detail !== undefined && data.detail !== null) {
            msg = humanizeDetail(data.detail, res.status);
          }
        } catch {
          const trimmed = raw.trim();
          if (trimmed && !trimmed.startsWith("<") && !trimmed.startsWith("{")) {
            msg = trimmed.slice(0, 300);
          }
        }
      }
    } catch {
      // оставляем стандартное сообщение со статусом
    }
    throw new Error(msg);
  }
  if (res.status === 204) return null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res.blob();
}

export const api = {
  status: () => req("GET", "/status"),
  getSettings: () => req("GET", "/settings"),
  saveSettings: (payload) => req("PUT", "/settings", payload),

  login: (payload) => req("POST", "/auth/login", payload),
  register: (payload) => req("POST", "/auth/register", payload),
  offline: () => req("POST", "/auth/offline"),
  logout: () => req("POST", "/auth/logout"),

  listCourses: () => req("GET", "/courses"),
  syncCourse: (id) => req("POST", `/courses/${encodeURIComponent(id)}/sync`),
  listCourseFiles: (id) => req("GET", `/courses/${encodeURIComponent(id)}/files`),
  openCourseFile: (cid, fid) => req("POST", `/courses/${encodeURIComponent(cid)}/files/${fid}/open`),

  listSessions: () => req("GET", "/sessions"),
  createSession: (payload) => req("POST", "/sessions", payload),
  patchSession: (id, payload) => req("PATCH", `/sessions/${encodeURIComponent(id)}`, payload),
  deleteSession: (id) => req("DELETE", `/sessions/${encodeURIComponent(id)}`),
  getSessionMessages: (id) => req("GET", `/sessions/${encodeURIComponent(id)}/messages`),

  ask: (payload) => req("POST", "/chat/ask", payload),
  getSource: ({ chunkId, courseId, docId }) => {
    const p = new URLSearchParams();
    if (chunkId) p.set("chunk_id", chunkId);
    if (courseId) p.set("course_id", courseId);
    if (docId) p.set("doc_id", docId);
    return req("GET", `/source?${p.toString()}`);
  },

  sendFeedback: (payload) => req("POST", "/feedback", payload),
  listBookmarks: () => req("GET", "/bookmarks"),
  addBookmark: (messageId, note = "") => req("POST", "/bookmarks", { message_id: messageId, note }),
  removeBookmark: (messageId) => req("DELETE", `/bookmarks/${messageId}`),

  search: (q, scope = "all", courseIds = [], hybrid = false) => {
    const p = new URLSearchParams({ q, scope, hybrid: String(hybrid) });
    if (courseIds.length) p.set("course_ids", courseIds.join(","));
    return req("GET", `/search?${p.toString()}`);
  },

  quizTopics: (cid) => req("GET", `/quiz/${encodeURIComponent(cid)}/topics`),
  quizQuestions: (cid, topic = null, includeDrafts = true) => {
    const p = new URLSearchParams({ include_drafts: String(includeDrafts) });
    if (topic) p.set("topic", topic);
    return req("GET", `/quiz/${encodeURIComponent(cid)}/questions?${p.toString()}`);
  },
  quizAnswer: (qid, selectedIndex) => req("POST", `/quiz/questions/${qid}/answer`, { selected_index: selectedIndex }),
  quizMyAttempts: (cid = null) => req("GET", cid ? `/quiz/my-attempts?course_id=${encodeURIComponent(cid)}` : "/quiz/my-attempts"),

  teacherCreateCourse: (payload) => req("POST", "/teacher/courses", payload),
  teacherDeleteCourse: (cid) => req("DELETE", `/teacher/courses/${encodeURIComponent(cid)}`),
  teacherUploadFile: (cid, file, docId = "", relPath = "") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("doc_id", docId);
    fd.append("rel_path", relPath);
    return req("POST", `/teacher/courses/${encodeURIComponent(cid)}/files`, fd, true);
  },
  teacherDeleteFile: (cid, fid) => req("DELETE", `/teacher/courses/${encodeURIComponent(cid)}/files/${fid}`),
  teacherBuildIndex: (cid) => req("POST", `/teacher/courses/${encodeURIComponent(cid)}/build-index`),
  teacherGenerateQuiz: (cid, maxQuestions = 5) =>
    req("POST", `/teacher/courses/${encodeURIComponent(cid)}/quiz/generate`, { max_questions: maxQuestions }),
  teacherCreateQuestion: (cid, payload) => req("POST", `/teacher/courses/${encodeURIComponent(cid)}/quiz/questions`, payload),
  teacherPatchQuestion: (qid, payload) => req("PATCH", `/teacher/quiz/questions/${qid}`, payload),
  teacherDeleteQuestion: (qid) => req("DELETE", `/teacher/quiz/questions/${qid}`),
  teacherCourseMembers: (cid) => req("GET", `/teacher/courses/${encodeURIComponent(cid)}/members`),
  teacherAddMembers: (cid, payload) => req("POST", `/teacher/courses/${encodeURIComponent(cid)}/members`, payload),
  teacherRemoveMember: (cid, userId) => req("DELETE", `/teacher/courses/${encodeURIComponent(cid)}/members/${userId}`),
  teacherAddGroup: (cid, group) => req("POST", `/teacher/courses/${encodeURIComponent(cid)}/groups`, { group }),
  teacherRemoveGroup: (cid, group) => req("DELETE", `/teacher/courses/${encodeURIComponent(cid)}/groups/${encodeURIComponent(group)}`),
  teacherSearchStudents: (q = "", group = "") => {
    const p = new URLSearchParams();
    if (q.trim()) p.set("q", q.trim());
    if (group.trim()) p.set("group", group.trim());
    const qs = p.toString();
    return req("GET", qs ? `/teacher/students?${qs}` : "/teacher/students");
  },
  teacherGroups: () => req("GET", "/teacher/groups"),
  teacherFeedback: (rating = null, courseId = "") => {
    const p = new URLSearchParams();
    if (rating === 1 || rating === -1) p.set("rating", String(rating));
    if (courseId) p.set("course_id", courseId);
    const qs = p.toString();
    return req("GET", qs ? `/teacher/feedback?${qs}` : "/teacher/feedback");
  },
  teacherFeedbackStats: () => req("GET", "/teacher/feedback/stats"),
  teacherExportFeedbackUrl: `${BASE}/teacher/feedback/export.csv`,
};
