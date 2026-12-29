import React, { useEffect, useState } from "react";
import { api } from "../api";
import { IconBook, IconCheck } from "./Icons";

export function QuizView({ courses, offlineMode }) {
  const remoteCourses = courses.filter((c) => c.remote || c.approved_quiz_count > 0);
  const [courseId, setCourseId] = useState("");
  const [topics, setTopics] = useState([]);
  const [attemptsStats, setAttemptsStats] = useState(null);
  const [questions, setQuestions] = useState([]);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [result, setResult] = useState(null);
  const [phase, setPhase] = useState("pick"); // pick | running | result
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!courseId && remoteCourses.length > 0) {
      setCourseId(remoteCourses[0].id);
    }
  }, [courses, courseId]);

  useEffect(() => {
    if (!courseId || offlineMode) return;
    setLoading(true);
    setError("");
    Promise.all([api.quizTopics(courseId), api.quizMyAttempts(courseId)])
      .then(([t, a]) => {
        setTopics(t);
        setAttemptsStats(a);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [courseId, offlineMode]);

  async function startTopic(topicName) {
    setError("");
    setLoading(true);
    try {
      const qs = await api.quizQuestions(courseId, topicName || null, false);
      if (!qs.length) {
        setError("По этой теме пока нет одобренных вопросов.");
        return;
      }
      setQuestions(qs);
      setCurrentIdx(0);
      setResult(null);
      setPhase("running");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function chooseOption(idx) {
    const q = questions[currentIdx];
    setLoading(true);
    try {
      const res = await api.quizAnswer(q.id, idx);
      setResult(res);
      setPhase("result");
      api.quizMyAttempts(courseId).then(setAttemptsStats).catch(() => {});
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function nextQuestion() {
    if (currentIdx + 1 < questions.length) {
      setCurrentIdx((i) => i + 1);
      setResult(null);
      setPhase("running");
    } else {
      setPhase("pick");
    }
  }

  if (offlineMode) {
    return (
      <div className="view-scroll">
        <div className="page-inner">
          <h1 className="page-heading">Самопроверка</h1>
          <div className="card">
            Самопроверка использует банк вопросов с центрального сервера. Войдите в аккаунт в настройках или перезапустите вход.
          </div>
        </div>
      </div>
    );
  }

  const currentQ = questions[currentIdx];

  return (
    <div className="view-scroll">
      <div className="page-inner">
        <h1 className="page-heading">Самопроверка</h1>
        <p className="page-sub">
          Проверь, как ты понял тему. Результат виден только тебе и не влияет на оценку за курс.
        </p>

        {error && <div className="error-banner">{error}</div>}

        {phase === "pick" && (
          <>
            <div className="field" style={{ maxWidth: 360 }}>
              <label>Курс</label>
              <select
                className="select"
                value={courseId}
                onChange={(e) => setCourseId(e.target.value)}
              >
                {remoteCourses.map((c) => (
                  <option key={c.id} value={c.id}>{c.title}</option>
                ))}
              </select>
            </div>

            {attemptsStats && attemptsStats.total > 0 && (
              <div className="stats-grid">
                <div className="stat-card">
                  <div className="stat-label">Всего попыток</div>
                  <div className="stat-value">{attemptsStats.total}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Верных ответов</div>
                  <div className="stat-value">{attemptsStats.correct}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Точность</div>
                  <div className="stat-value">
                    {attemptsStats.accuracy !== null
                      ? `${Math.round(attemptsStats.accuracy * 100)}%`
                      : "—"}
                  </div>
                </div>
              </div>
            )}

            {loading && <div className="muted">Загрузка тем...</div>}
            {!loading && topics.length === 0 && (
              <div className="empty-state">
                Преподаватель ещё не опубликовал вопросы для самопроверки по этому курсу.
              </div>
            )}

            {topics.map((t, i) => (
              <div className="card" key={i}>
                <div className="row-between">
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 16 }}>{t.topic || "Общие вопросы"}</div>
                    <div className="muted" style={{ fontSize: 13 }}>
                      {t.source_ref || t.doc_id || "Материалы курса"} · Вопросов: {t.questions_count}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => startTopic(t.topic)}
                  >
                    Начать тест
                  </button>
                </div>
              </div>
            ))}
          </>
        )}

        {phase === "running" && currentQ && (
          <div className="card" style={{ padding: 24 }}>
            <div className="row-between" style={{ marginBottom: 14 }}>
              <span className="course-pill">{currentQ.topic || "Самопроверка"}</span>
              <span className="muted" style={{ fontSize: 13 }}>
                Вопрос {currentIdx + 1} из {questions.length}
              </span>
            </div>
            <h2 style={{ fontSize: 21, margin: "0 0 8px" }}>{currentQ.question}</h2>
            <p className="muted" style={{ margin: "0 0 18px" }}>
              Выбери один вариант, чтобы увидеть разбор.
            </p>

            {currentQ.options.map((opt, idx) => (
              <button
                key={idx}
                type="button"
                className="quiz-option"
                disabled={loading}
                onClick={() => chooseOption(idx)}
              >
                {opt}
              </button>
            ))}

            <button
              type="button"
              className="btn btn-sm"
              style={{ marginTop: 8 }}
              onClick={() => setPhase("pick")}
            >
              Выйти из теста
            </button>
          </div>
        )}

        {phase === "result" && currentQ && result && (
          <div className="card" style={{ padding: 24 }}>
            <div className="row-between" style={{ marginBottom: 10 }}>
              <span className={`quiz-result-badge ${result.is_correct ? "ok" : "err"}`}>
                {result.is_correct && <IconCheck size={15} />}
                {result.is_correct ? "Правильный ответ" : "Неверный ответ"}
              </span>
              <span className="muted" style={{ fontSize: 13 }}>
                Вопрос {currentIdx + 1} из {questions.length}
              </span>
            </div>

            <div style={{ fontWeight: 700, fontSize: 18, marginBottom: 12 }}>
              {currentQ.options[result.correct_index]}
            </div>

            {result.explanation && (
              <p style={{ margin: "0 0 12px", color: "var(--text-2)" }}>{result.explanation}</p>
            )}

            {result.evidence && (
              <div
                style={{
                  background: "var(--highlight)",
                  borderRadius: 10,
                  padding: "10px 14px",
                  fontSize: 13.5,
                  marginBottom: 12,
                }}
              >
                «{result.evidence}»
              </div>
            )}

            {result.source_ref && (
              <div className="row-gap muted" style={{ fontSize: 13, marginBottom: 16 }}>
                <IconBook size={15} />
                Источник: {result.source_ref}
              </div>
            )}

            <div className="row-gap">
              <button type="button" className="btn btn-primary" onClick={nextQuestion}>
                {currentIdx + 1 < questions.length ? "Следующий вопрос" : "К списку тем"}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setResult(null);
                  setPhase("running");
                }}
              >
                Пройти ещё раз
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
