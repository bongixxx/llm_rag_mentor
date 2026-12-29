import React, { useState } from "react";
import { api } from "../api";
import { BrandLogo } from "./Icons";

export function AuthView({ defaultServerUrl, onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [serverUrl, setServerUrl] = useState(defaultServerUrl || "http://localhost:8000");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res =
        mode === "login"
          ? await api.login({ username, password, server_url: serverUrl })
          : await api.register({
              username,
              password,
              full_name: fullName,
              invite_code: inviteCode || null,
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
                placeholder="Необязательно"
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

          {mode === "register" && (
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
