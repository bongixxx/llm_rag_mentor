import React, { useState } from "react";
import { api } from "../api";
import { BrandLogo } from "./Icons";

const GROUP_RE = /^[А-ЯЁA-Z]{1,10}-\d{1,10}[А-ЯЁA-Z]?$/;

function normalizeGroup(raw) {
  return (raw || "")
    .replace(/[–—‐]/g, "-")
    .replace(/\s+/g, "")
    .toUpperCase();
}

export function AuthView({ defaultServerUrl, onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [role, setRole] = useState("student");
  const [serverUrl, setServerUrl] = useState(defaultServerUrl || "http://localhost:8000");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [academicGroup, setAcademicGroup] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [teacherCode, setTeacherCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    if (mode === "register") {
      if (!fullName.trim()) {
        setError("Укажите имя и фамилию.");
        return;
      }
      if (role === "student") {
        const norm = normalizeGroup(academicGroup);
        if (!GROUP_RE.test(norm)) {
          setError("Укажите академическую группу в формате РИ-340912.");
          return;
        }
      } else if (!teacherCode.trim()) {
        setError("Укажите код преподавателя.");
        return;
      }
    }
    setBusy(true);
    try {
      const res =
        mode === "login"
          ? await api.login({ username, password, server_url: serverUrl })
          : await api.register({
              username,
              password,
              full_name: fullName.trim(),
              role,
              academic_group: role === "student" ? normalizeGroup(academicGroup) : "",
              invite_code: role === "student" ? inviteCode || null : null,
              teacher_code: role === "teacher" ? teacherCode || null : null,
              server_url: serverUrl,
            });
      onAuthenticated(res);
    } catch (err) {
      setError(err.message || "Не удалось выполнить вход.");
    } finally {
      setBusy(false);
    }
  }

  async function handleOffline() {
    setError("");
    setBusy(true);
    try {
      const res = await api.offline();
      onAuthenticated(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-card">
        <div className="brand" style={{ justifyContent: "center", paddingBottom: 10 }}>
          <BrandLogo size={34} />
          <span className="brand-name" style={{ fontSize: 24 }}>Аргумент</span>
        </div>
        <p className="page-sub" style={{ textAlign: "center", marginBottom: 18 }}>
          Локальный ИИ-наставник по материалам курса
        </p>

        <div className="tabs" style={{ justifyContent: "center" }}>
          <button
            type="button"
            className={`tab-btn ${mode === "login" ? "active" : ""}`}
            onClick={() => { setMode("login"); setError(""); }}
          >
            Вход
          </button>
          <button
            type="button"
            className={`tab-btn ${mode === "register" ? "active" : ""}`}
            onClick={() => { setMode("register"); setError(""); }}
          >
            Регистрация
          </button>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label>Адрес сервера</label>
            <input
              className="input"
              value={serverUrl}
              onChange={(e) => setServerUrl(e.target.value)}
              placeholder="http://localhost:8000"
              required
            />
          </div>

          {mode === "register" && (
            <div className="field">
              <label>Роль</label>
              <div className="tabs" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className={`tab-btn ${role === "student" ? "active" : ""}`}
                  onClick={() => { setRole("student"); setError(""); }}
                >
                  Студент
                </button>
                <button
                  type="button"
                  className={`tab-btn ${role === "teacher" ? "active" : ""}`}
                  onClick={() => { setRole("teacher"); setError(""); }}
                >
                  Преподаватель
                </button>
              </div>
            </div>
          )}

          <div className="field">
            <label>Логин</label>
            <input
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              required
            />
          </div>

          {mode === "register" && (
            <div className="field">
              <label>Имя и фамилия</label>
              <input
                className="input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Иванов Иван"
                required
              />
            </div>
          )}

          {mode === "register" && role === "student" && (
            <div className="field">
              <label>Академическая группа</label>
              <input
                className="input"
                value={academicGroup}
                onChange={(e) => setAcademicGroup(e.target.value.toUpperCase())}
                placeholder="РИ-340912"
                required
              />
            </div>
          )}

          <div className="field">
            <label>Пароль</label>
            <input
              className="input"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
            />
          </div>

          {mode === "register" && role === "student" && (
            <div className="field">
              <label>Код приглашения</label>
              <input
                className="input"
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value)}
                placeholder="Если требуется преподавателем"
              />
            </div>
          )}

          {mode === "register" && role === "teacher" && (
            <div className="field">
              <label>Код преподавателя</label>
              <input
                className="input"
                type="password"
                value={teacherCode}
                onChange={(e) => setTeacherCode(e.target.value)}
                placeholder="Выдаётся администратором сервера (TEACHER_INVITE_CODE)"
                required
              />
            </div>
          )}

          <button type="submit" className="btn btn-primary btn-full" disabled={busy}>
            {busy ? "Подождите..." : mode === "login" ? "Войти" : "Создать аккаунт"}
          </button>
        </form>

        <div style={{ marginTop: 12, textAlign: "center" }}>
          <button
            type="button"
            className="btn btn-full"
            onClick={handleOffline}
            disabled={busy}
          >
            Работать офлайн (локальные материалы)
          </button>
        </div>
      </div>
    </div>
  );
}
