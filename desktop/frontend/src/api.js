const BASE = "/local";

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
  const res = await fetch(`${BASE}${path}`, opts);
  if (!res.ok) {
    let msg = `Ошибка ${res.status}`;
    try {
      const raw = await res.text();
      if (raw) {
        try {
          const data = JSON.parse(raw);
          msg = data && data.detail ? String(data.detail) : raw.slice(0, 300);
        } catch {
          msg = raw.slice(0, 300);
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
