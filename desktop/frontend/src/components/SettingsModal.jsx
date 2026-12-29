import React, { useState } from "react";
import { api } from "../api";
import { IconClose } from "./Icons";

export function SettingsModal({ settings, onClose, onSaved }) {
  const [form, setForm] = useState({
    server_url: settings?.server_url || "http://localhost:8000",
    lmstudio_url: settings?.lmstudio_url || "http://localhost:1234/v1",
    llm_model: settings?.llm_model || "qwen3.5-9b-instruct",
    embed_model: settings?.embed_model || "text-embedding-bge-m3",
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      const updated = await api.saveSettings(form);
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="row-between" style={{ marginBottom: 14 }}>
          <strong style={{ fontSize: 17 }}>Настройки подключения</strong>
          <button type="button" className="icon-btn" onClick={onClose}>
            <IconClose size={18} />
          </button>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <form onSubmit={save}>
          <div className="field">
            <label>Адрес центрального сервера</label>
            <input
              className="input"
              value={form.server_url}
              onChange={(e) => setForm({ ...form, server_url: e.target.value })}
            />
          </div>
          <div className="field">
            <label>Адрес LM Studio (локально)</label>
            <input
              className="input"
              value={form.lmstudio_url}
              onChange={(e) => setForm({ ...form, lmstudio_url: e.target.value })}
            />
          </div>
          <div className="field">
            <label>Модель LLM</label>
            <input
              className="input"
              value={form.llm_model}
              onChange={(e) => setForm({ ...form, llm_model: e.target.value })}
            />
          </div>
          <div className="field">
            <label>Модель эмбеддингов</label>
            <input
              className="input"
              value={form.embed_model}
              onChange={(e) => setForm({ ...form, embed_model: e.target.value })}
            />
          </div>
          <div className="row-gap" style={{ justifyContent: "flex-end", marginTop: 16 }}>
            <button type="button" className="btn" onClick={onClose}>Отмена</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Сохранение..." : "Сохранить"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
