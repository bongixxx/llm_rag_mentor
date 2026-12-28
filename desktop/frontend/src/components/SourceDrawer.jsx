import React, { useState } from "react";
import { api } from "../api";
import { IconClose, IconExternal } from "./Icons";

function highlightEvidence(text, evidenceList) {
  if (!text || !evidenceList || evidenceList.length === 0) return text;
  const cleanQuotes = evidenceList
    .map((q) => (q || "").trim())
    .filter((q) => q.length >= 12);
  if (cleanQuotes.length === 0) return text;

  let parts = [{ text, mark: false }];
  for (const quote of cleanQuotes) {
    const next = [];
    const needle = quote.toLowerCase();
    for (const part of parts) {
      if (part.mark) {
        next.push(part);
        continue;
      }
      const idx = part.text.toLowerCase().indexOf(needle);
      if (idx === -1) {
        next.push(part);
        continue;
      }
      if (idx > 0) next.push({ text: part.text.slice(0, idx), mark: false });
      next.push({ text: part.text.slice(idx, idx + quote.length), mark: true });
      if (idx + quote.length < part.text.length) {
        next.push({ text: part.text.slice(idx + quote.length), mark: false });
      }
    }
    parts = next;
  }

  return parts.map((p, i) =>
    p.mark ? (
      <mark key={i} className="cite-mark">{p.text}</mark>
    ) : (
      <React.Fragment key={i}>{p.text}</React.Fragment>
    )
  );
}

export function SourceDrawer({ sourceData, evidence, onClose }) {
  const [opening, setOpening] = useState(false);
  const [openMsg, setOpenMsg] = useState("");

  if (!sourceData) return null;

  const srcName = (sourceData.source || sourceData.doc_title || "document").split("/").pop();
  const extMatch = srcName.match(/\.(pdf|docx|pptx|xlsx)$/i);
  const ext = extMatch ? extMatch[1].toLowerCase() : "doc";

  async function handleOpenOriginal() {
    setOpenMsg("");
    setOpening(true);
    try {
      const files = await api.listCourseFiles(sourceData.course_id);
      const match = files.find(
        (f) =>
          (sourceData.doc_id && f.doc_id === sourceData.doc_id) ||
          (sourceData.source && (f.rel_path === sourceData.source || f.filename === srcName))
      );
      if (!match) {
        setOpenMsg("Оригинальный файл не найден на сервере для этого курса.");
        return;
      }
      await api.openCourseFile(sourceData.course_id, match.id);
    } catch (err) {
      setOpenMsg(err.message || "Не удалось открыть документ.");
    } finally {
      setOpening(false);
    }
  }

  return (
    <aside className="source-drawer">
      <div className="drawer-head">
        <span>Источник</span>
        <button type="button" className="icon-btn" onClick={onClose} title="Закрыть">
          <IconClose size={18} />
        </button>
      </div>

      <div className="drawer-file-meta">
        <div className={`file-ext-badge ${ext}`}>{ext}</div>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 700, fontSize: 13.5, wordBreak: "break-word" }}>
            {sourceData.doc_title}
          </div>
          <div className="muted" style={{ fontSize: 12 }}>
            {sourceData.source || sourceData.doc_id}
            {sourceData.active_section ? ` · §${sourceData.active_section}` : ""}
          </div>
        </div>
      </div>

      <div className="drawer-paper-wrap">
        <div className="drawer-paper">
          <div className="drawer-paper-doc">
            {sourceData.doc_title}
          </div>
          {(sourceData.sections || []).map((sec) => {
            const isActive =
              (sourceData.active_chunk_id && sec.chunk_id === sourceData.active_chunk_id) ||
              (sourceData.active_section && sec.section === sourceData.active_section);
            return (
              <div
                key={sec.chunk_id || sec.section}
                className={`drawer-section ${isActive ? "active" : ""}`}
              >
                <div className="drawer-section-title">
                  {sec.section && /^\d/.test(sec.section) ? `§${sec.section} ` : ""}
                  {sec.section_title}
                </div>
                <div style={{ whiteSpace: "pre-wrap" }}>
                  {isActive ? highlightEvidence(sec.text, evidence) : sec.text}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="drawer-foot">
        {openMsg && <div className="error-banner" style={{ marginBottom: 8 }}>{openMsg}</div>}
        <button
          type="button"
          className="btn btn-full"
          onClick={handleOpenOriginal}
          disabled={opening}
        >
          <IconExternal size={16} />
          {opening ? "Открываю..." : "Открыть документ"}
        </button>
      </div>
    </aside>
  );
}
