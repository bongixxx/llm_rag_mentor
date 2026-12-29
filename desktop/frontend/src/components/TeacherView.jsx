import React, { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { IconCheck, IconTrash, IconUpload } from "./Icons";

export function TeacherView({ courses, onCoursesChanged }) {
  const [tab, setTab] = useState("courses");
  const [selectedId, setSelectedId] = useState("");
  const [files, setFiles] = useState([]);
  const [questions, setQuestions] = useState([]);
  const [qFilter, setQFilter] = useState("all");
  const [fbStats, setFbStats] = useState(null);
  const [fbList, setFbList] = useState([]);
  const [fbFilter, setFbFilter] = useState("all");

  const [newTitle, setNewTitle] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [manualQ, setManualQ] = useState({
    topic: "",
    source_ref: "",
    question: "",
    opt0: "",
    opt1: "",
    opt2: "",
    correct_index: 0,
    explanation: "",
  });

  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [toast, setToast] = useState(null); // { type: "ok" | "err", text: string }
  const toastTimerRef = useRef(null);
  const fileInputRef = useRef(null);

  const remoteCourses = courses.filter((c) => c.remote);
  const selectedCourse = remoteCourses.find((c) => c.id === selectedId) || null;

  function notify(type, text) {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    if (type === "ok") {
      setMsg(text);
      setErr("");
      toastTimerRef.current = setTimeout(() => setToast(null), 6000);
    } else {
      setErr(text);
      setMsg("");
    }
    setToast({ type, text });
  }

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!selectedId && remoteCourses.length > 0) {
      setSelectedId(remoteCourses[0].id);
    }
  }, [courses, selectedId]);

  useEffect(() => {
    if (!selectedId) {
      setFiles([]);
      setQuestions([]);
      return;
    }
    if (tab === "courses") {
      api.listCourseFiles(selectedId).then(setFiles).catch((e) => setErr(e.message));
    } else if (tab === "quiz") {
      api.quizQuestions(selectedId, null, true).then(setQuestions).catch((e) => setErr(e.message));
    }
  }, [selectedId, tab]);

  useEffect(() => {
    if (tab !== "feedback") return;
    const ratingParam = fbFilter === "pos" ? 1 : fbFilter === "neg" ? -1 : null;
    Promise.all([api.teacherFeedbackStats(), api.teacherFeedback(ratingParam)])
      .then(([st, list]) => {
        setFbStats(st);
        setFbList(list);
      })
      .catch((e) => setErr(e.message));
  }, [tab, fbFilter]);

  async function handleCreateCourse(e) {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      const created = await api.teacherCreateCourse({ title: newTitle, description: newDesc });
      setNewTitle("");
      setNewDesc("");
      setSelectedId(created.id);
      await onCoursesChanged();
      notify("ok", `Курс «${created.title}» (${created.id}) успешно создан и сохранён на сервере.`);
    } catch (e2) {
      notify("err", `Ошибка создания курса: ${e2.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleUploadFiles(fileList) {
    if (!selectedId || !fileList?.length) return;
    setBusy(true);
    setErr("");
    setMsg("");
    let okCount = 0;
    const failed = [];
    try {
      for (const f of fileList) {
        try {
          await api.teacherUploadFile(selectedId, f);
          okCount += 1;
        } catch (e2) {
          failed.push(`${f.name}: ${e2.message}`);
        }
      }
      setFiles(await api.listCourseFiles(selectedId));
      await onCoursesChanged();
      if (failed.length === 0) {
        notify("ok", `Успешно загружено файлов на сервер: ${okCount}.`);
      } else if (okCount > 0) {
        notify("err", `Загружено: ${okCount}, ошибки (${failed.length}): ${failed.join("; ")}`);
      } else {
        notify("err", `Не удалось загрузить файлы: ${failed.join("; ")}`);
      }
    } catch (e2) {
      notify("err", `Ошибка загрузки файлов: ${e2.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleBuildIndex() {
    if (!selectedId) return;
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      const res = await api.teacherBuildIndex(selectedId);
      await onCoursesChanged();
      notify("ok", `Индекс собран и загружен: ${res.chunks_count} фрагментов из ${res.converted_files} файлов.`);
    } catch (e2) {
      notify("err", `Не удалось собрать индекс: ${e2.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateQuiz() {
    if (!selectedId) return;
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      const res = await api.teacherGenerateQuiz(selectedId, 5);
      setQuestions(await api.quizQuestions(selectedId, null, true));
      notify("ok", `Создано черновиков вопросов: ${res.generated}. Проверьте и одобрите их ниже.`);
    } catch (e2) {
      notify("err", `Ошибка генерации вопросов: ${e2.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateManualQ(e) {
    e.preventDefault();
    const opts = [manualQ.opt0, manualQ.opt1, manualQ.opt2].map((s) => s.trim()).filter(Boolean);
    if (!manualQ.question.trim() || opts.length < 2) return;
    setBusy(true);
    setErr("");
    try {
      await api.teacherCreateQuestion(selectedId, {
        topic: manualQ.topic,
        source_ref: manualQ.source_ref,
        question: manualQ.question,
        options: opts,
        correct_index: Math.min(Number(manualQ.correct_index), opts.length - 1),
        explanation: manualQ.explanation,
        is_approved: true,
      });
      setManualQ({ topic: "", source_ref: "", question: "", opt0: "", opt1: "", opt2: "", correct_index: 0, explanation: "" });
      setQuestions(await api.quizQuestions(selectedId, null, true));
      await onCoursesChanged();
      notify("ok", "Вопрос успешно добавлен в банк самопроверки.");
    } catch (e2) {
      notify("err", `Не удалось добавить вопрос: ${e2.message}`);
    } finally {
      setBusy(false);
    }
  }

  const filteredQuestions = questions.filter((q) => {
    if (qFilter === "draft") return !q.is_approved;
    if (qFilter === "approved") return q.is_approved;
    return true;
  });

  return (
    <div className="view-scroll">
      <div className="page-inner">
        <h1 className="page-heading">Кабинет преподавателя</h1>
        <p className="page-sub">
          Управление курсами, загрузка материалов (.docx, .pdf, .pptx, .xlsx), банк самопроверки и отзывы студентов.
        </p>

        <div className="tabs">
          <button
            type="button"
            className={`tab-btn ${tab === "courses" ? "active" : ""}`}
            onClick={() => { setTab("courses"); setMsg(""); setErr(""); }}
          >
            Курсы и материалы
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === "quiz" ? "active" : ""}`}
            onClick={() => { setTab("quiz"); setMsg(""); setErr(""); }}
          >
            Банк вопросов
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === "feedback" ? "active" : ""}`}
            onClick={() => { setTab("feedback"); setMsg(""); setErr(""); }}
          >
            Отзывы и KPI
          </button>
        </div>

        {err && <div className="error-banner">{err}</div>}
        {msg && <div className="info-banner">{msg}</div>}

        {tab === "courses" && (
          <>
            <form className="card" onSubmit={handleCreateCourse}>
              <div style={{ fontWeight: 700, marginBottom: 10 }}>Создать новый курс</div>
              <div className="row-gap">
                <input
                  className="input"
                  style={{ flex: 2 }}
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="Название курса"
                  required
                />
                <input
                  className="input"
                  style={{ flex: 2 }}
                  value={newDesc}
                  onChange={(e) => setNewDesc(e.target.value)}
                  placeholder="Краткое описание"
                />
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  Создать
                </button>
              </div>
            </form>

            {remoteCourses.length > 0 && (
              <div className="card">
                <div className="row-between" style={{ marginBottom: 14, flexWrap: "wrap" }}>
                  <div className="field" style={{ marginBottom: 0, minWidth: 260 }}>
                    <label>Выбранный курс</label>
                    <select
                      className="select"
                      value={selectedId}
                      onChange={(e) => setSelectedId(e.target.value)}
                    >
                      {remoteCourses.map((c) => (
                        <option key={c.id} value={c.id}>{c.title} ({c.id})</option>
                      ))}
                    </select>
                  </div>
                  <div className="row-gap">
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={busy || !files.length}
                      onClick={handleBuildIndex}
                    >
                      {busy ? "Обработка..." : "Собрать и загрузить индекс (LM Studio)"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger"
                      disabled={busy}
                      onClick={async () => {
                        if (!selectedId) return;
                        const title = selectedCourse?.title || selectedId;
                        setBusy(true);
                        try {
                          await api.teacherDeleteCourse(selectedId);
                          setSelectedId("");
                          await onCoursesChanged();
                          notify("ok", `Курс «${title}» удалён с сервера.`);
                        } catch (e2) {
                          notify("err", `Не удалось удалить курс: ${e2.message}`);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      Удалить курс
                    </button>
                  </div>
                </div>

                {selectedCourse && (
                  <div style={{ marginBottom: 14 }}>
                    {selectedCourse.has_index_bundle ? (
                      <span className="quiz-result-badge ok" style={{ marginBottom: 0 }}>
                        <IconCheck size={14} />
                        Индекс готов ({selectedCourse.chunks_count} фрагм.)
                      </span>
                    ) : (
                      <span className="course-status-warn">
                        Файлы на сервере, индекс ещё не собран (нужна LM Studio)
                      </span>
                    )}
                  </div>
                )}

                <div
                  className={`dropzone ${drag ? "drag" : ""}`}
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                  onDragLeave={() => setDrag(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDrag(false);
                    handleUploadFiles(Array.from(e.dataTransfer.files || []));
                  }}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept=".docx,.pdf,.pptx,.xlsx"
                    style={{ display: "none" }}
                    onChange={(e) => {
                      handleUploadFiles(Array.from(e.target.files || []));
                      e.target.value = "";
                    }}
                  />
                  <div style={{ color: "var(--accent)", marginBottom: 6 }}><IconUpload size={26} /></div>
                  <div style={{ fontWeight: 700 }}>Перетащи документы сюда или выбери файлы</div>
                  <div className="muted" style={{ fontSize: 13 }}>
                    Поддерживаются .docx, .pdf, .pptx, .xlsx
                  </div>
                </div>

                <div className="starter-label">Файлы курса ({files.length})</div>
                {files.length === 0 && <div className="muted">Пока нет загруженных файлов.</div>}
                {files.map((f) => (
                  <div className="row-between" key={f.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
                    <div>
                      <strong style={{ fontSize: 13.5 }}>{f.filename}</strong>
                      <div className="muted" style={{ fontSize: 12 }}>
                        {(f.size_bytes / 1024).toFixed(1)} КБ · {f.file_ext}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      onClick={async () => {
                        try {
                          await api.teacherDeleteFile(selectedId, f.id);
                          setFiles(await api.listCourseFiles(selectedId));
                          await onCoursesChanged();
                          notify("ok", `Файл «${f.filename}» удалён.`);
                        } catch (e2) {
                          notify("err", `Не удалось удалить файл: ${e2.message}`);
                        }
                      }}
                    >
                      <IconTrash size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {tab === "quiz" && (
          <>
            <div className="row-between" style={{ marginBottom: 14, flexWrap: "wrap" }}>
              <select
                className="select"
                style={{ maxWidth: 320 }}
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
              >
                {remoteCourses.map((c) => (
                  <option key={c.id} value={c.id}>{c.title}</option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy || !selectedId}
                onClick={handleGenerateQuiz}
              >
                {busy ? "Генерация..." : "Сгенерировать 5 черновиков (LM Studio)"}
              </button>
            </div>

            <form className="card" onSubmit={handleCreateManualQ}>
              <div style={{ fontWeight: 700, marginBottom: 10 }}>Добавить вопрос вручную</div>
              <div className="row-gap" style={{ marginBottom: 8 }}>
                <input className="input" style={{ flex: 1 }} placeholder="Тема" value={manualQ.topic} onChange={(e) => setManualQ({ ...manualQ, topic: e.target.value })} />
                <input className="input" style={{ flex: 1 }} placeholder="Ссылка на источник (напр. D02-1 §3)" value={manualQ.source_ref} onChange={(e) => setManualQ({ ...manualQ, source_ref: e.target.value })} />
              </div>
              <input className="input" style={{ marginBottom: 8 }} placeholder="Текст вопроса" value={manualQ.question} onChange={(e) => setManualQ({ ...manualQ, question: e.target.value })} required />
              <div className="row-gap" style={{ marginBottom: 8 }}>
                <input className="input" style={{ flex: 1 }} placeholder="Вариант 1" value={manualQ.opt0} onChange={(e) => setManualQ({ ...manualQ, opt0: e.target.value })} required />
                <input className="input" style={{ flex: 1 }} placeholder="Вариант 2" value={manualQ.opt1} onChange={(e) => setManualQ({ ...manualQ, opt1: e.target.value })} required />
                <input className="input" style={{ flex: 1 }} placeholder="Вариант 3 (необяз.)" value={manualQ.opt2} onChange={(e) => setManualQ({ ...manualQ, opt2: e.target.value })} />
              </div>
              <div className="row-gap">
                <select className="select" style={{ width: 170 }} value={manualQ.correct_index} onChange={(e) => setManualQ({ ...manualQ, correct_index: Number(e.target.value) })}>
                  <option value={0}>Верный: вариант 1</option>
                  <option value={1}>Верный: вариант 2</option>
                  <option value={2}>Верный: вариант 3</option>
                </select>
                <input className="input" style={{ flex: 1 }} placeholder="Пояснение / разбор" value={manualQ.explanation} onChange={(e) => setManualQ({ ...manualQ, explanation: e.target.value })} />
                <button type="submit" className="btn btn-primary" disabled={busy || !selectedId}>Добавить</button>
              </div>
            </form>

            <div className="tabs">
              {[["all", "Все"], ["draft", "Черновики"], ["approved", "Одобренные"]].map(([k, lbl]) => (
                <button key={k} type="button" className={`tab-btn ${qFilter === k ? "active" : ""}`} onClick={() => setQFilter(k)}>
                  {lbl}
                </button>
              ))}
            </div>

            {filteredQuestions.map((q) => (
              <div className="card" key={q.id}>
                <div className="row-between" style={{ marginBottom: 6 }}>
                  <div className="row-gap">
                    <span className={`quiz-result-badge ${q.is_approved ? "ok" : ""}`} style={{ marginBottom: 0 }}>
                      {q.is_approved ? "Одобрен" : "Черновик"}
                    </span>
                    <strong>{q.topic || "Без темы"}</strong>
                    {q.source_ref && <span className="muted" style={{ fontSize: 12.5 }}>{q.source_ref}</span>}
                  </div>
                  <div className="row-gap">
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={async () => {
                        await api.teacherPatchQuestion(q.id, { is_approved: !q.is_approved });
                        setQuestions(await api.quizQuestions(selectedId, null, true));
                        await onCoursesChanged();
                      }}
                    >
                      <IconCheck size={14} />
                      {q.is_approved ? "В черновики" : "Одобрить"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      onClick={async () => {
                        await api.teacherDeleteQuestion(q.id);
                        setQuestions(await api.quizQuestions(selectedId, null, true));
                        await onCoursesChanged();
                      }}
                    >
                      <IconTrash size={14} />
                    </button>
                  </div>
                </div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>{q.question}</div>
                <ul className="md-ul" style={{ marginBottom: 4 }}>
                  {q.options.map((o, i) => (
                    <li key={i} style={{ fontWeight: i === q.correct_index ? 700 : 400, color: i === q.correct_index ? "var(--ok-text)" : undefined }}>
                      {o}
                    </li>
                  ))}
                </ul>
                {q.evidence && <div className="muted" style={{ fontSize: 12.5 }}>Цитата: «{q.evidence}»</div>}
              </div>
            ))}
          </>
        )}

        {tab === "feedback" && (
          <>
            {fbStats && (
              <div className="stats-grid">
                <div className="stat-card">
                  <div className="stat-label">Всего оценок</div>
                  <div className="stat-value">{fbStats.total}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Доля верных (KPI ≥ 80%)</div>
                  <div
                    className="stat-value"
                    style={{
                      color:
                        fbStats.accuracy === null
                          ? undefined
                          : fbStats.kpi_met
                            ? "var(--ok-text)"
                            : "var(--err-text)",
                    }}
                  >
                    {fbStats.accuracy !== null ? `${Math.round(fbStats.accuracy * 100)}%` : "—"}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">👍 / 👎</div>
                  <div className="stat-value">{fbStats.positive} / {fbStats.negative}</div>
                </div>
              </div>
            )}

            <div className="row-between" style={{ marginBottom: 14, flexWrap: "wrap" }}>
              <div className="tabs" style={{ marginBottom: 0 }}>
                {[["all", "Все"], ["neg", "С замечаниями"], ["pos", "Положительные"]].map(([k, lbl]) => (
                  <button key={k} type="button" className={`tab-btn ${fbFilter === k ? "active" : ""}`} onClick={() => setFbFilter(k)}>
                    {lbl}
                  </button>
                ))}
              </div>
              <a className="btn btn-sm" href={api.teacherExportFeedbackUrl} download="feedback_export.csv">
                Экспорт CSV
              </a>
            </div>

            {fbStats && Object.keys(fbStats.by_reason || {}).length > 0 && (
              <div className="card">
                <div className="starter-label">Причины замечаний</div>
                <div className="reason-chips">
                  {Object.entries(fbStats.by_reason).map(([r, cnt]) => (
                    <span className="course-pill" key={r}>{r}: {cnt}</span>
                  ))}
                </div>
              </div>
            )}

            {fbList.length === 0 && <div className="empty-state">Оценок пока нет.</div>}
            {fbList.map((f) => (
              <div className="card" key={f.id}>
                <div className="row-between" style={{ marginBottom: 6 }}>
                  <div className="row-gap">
                    <span className={`quiz-result-badge ${f.rating === 1 ? "ok" : "err"}`} style={{ marginBottom: 0 }}>
                      {f.rating === 1 ? "👍 Верно" : "👎 Замечание"}
                    </span>
                    <strong>{f.username || "студент"}</strong>
                    {f.reason && <span className="course-pill">{f.reason}</span>}
                  </div>
                  <span className="muted" style={{ fontSize: 12 }}>
                    {(f.created_at || "").slice(0, 16).replace("T", " ")}
                  </span>
                </div>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>{f.question}</div>
                <div className="muted" style={{ fontSize: 13 }}>{f.answer}</div>
                {f.sources?.length > 0 && (
                  <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
                    Источники: {f.sources.join("; ")}
                  </div>
                )}
              </div>
            ))}
          </>
        )}
      </div>

      {toast && (
        <div className={`toast ${toast.type}`} role="status">
          <span style={{ flex: 1 }}>{toast.text}</span>
          <button
            type="button"
            className="toast-close"
            onClick={() => setToast(null)}
            aria-label="Закрыть уведомление"
          >
            ×
          </button>
        </div>
      )}
    </div>
  );
}
