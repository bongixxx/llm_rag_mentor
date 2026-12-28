import React from "react";

function renderInline(text) {
  const parts = [];
  const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m;
  let key = 0;
  while ((m = regex.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) {
      parts.push(<strong key={key++}>{tok.slice(2, -2)}</strong>);
    } else {
      parts.push(<code key={key++} className="inline-code">{tok.slice(1, -1)}</code>);
    }
    last = m.index + tok.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function MarkdownBody({ text }) {
  if (!text) return null;
  const blocks = [];
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const ln = lines[i];
    if (!ln.trim()) {
      i++;
      continue;
    }

    // Таблица Markdown
    if (ln.trim().startsWith("|") && i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) {
      const tblLines = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        tblLines.push(lines[i].trim());
        i++;
      }
      const parseRow = (r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const header = parseRow(tblLines[0]);
      const bodyRows = tblLines.slice(2).map(parseRow);
      blocks.push(
        <div className="md-table-wrap" key={key++}>
          <table className="md-table">
            <thead>
              <tr>{header.map((h, ci) => <th key={ci}>{renderInline(h)}</th>)}</tr>
            </thead>
            <tbody>
              {bodyRows.map((row, ri) => (
                <tr key={ri}>{row.map((c, ci) => <td key={ci}>{renderInline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Нумерованный список с фиолетовыми кружками как на макете v3
    if (/^\d+\.\s+/.test(ln.trim())) {
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const m = lines[i].trim().match(/^(\d+)\.\s+(.*)$/);
        items.push({ num: m[1], text: m[2] });
        i++;
      }
      blocks.push(
        <div className="md-num-list" key={key++}>
          {items.map((it, idx) => (
            <div className="md-num-item" key={idx}>
              <span className="md-num-badge">{it.num}</span>
              <div className="md-num-text">{renderInline(it.text)}</div>
            </div>
          ))}
        </div>
      );
      continue;
    }

    // Маркированный список
    if (/^[-*•]\s+/.test(ln.trim())) {
      const items = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*•]\s+/, ""));
        i++;
      }
      blocks.push(
        <ul className="md-ul" key={key++}>
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ul>
      );
      continue;
    }

    // Обычный абзац
    const para = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trim().startsWith("|") &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim())
    ) {
      para.push(lines[i].trim());
      i++;
    }
    blocks.push(<p className="md-p" key={key++}>{renderInline(para.join(" "))}</p>);
  }

  return <div className="md-body">{blocks}</div>;
}
