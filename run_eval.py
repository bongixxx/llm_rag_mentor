"""Прогон контрольных вопросов и автоматическая оценка.

python run_eval.py                    # пилотная выборка (12 вопросов)
python run_eval.py --set all          # все вопросы
python run_eval.py --set Q03,Q48,Q57  # конкретные
Результаты: results/<время>/{report.md, results.csv, results.json}
"""
import argparse
import csv
import json
import re
import statistics as st
import sys
import time
from pathlib import Path

import config as C
import rag
from textmatch import phrase_hit, stems

PILOT = ["Q03", "Q15", "Q22", "Q26", "Q30",   # прямые, разной сложности
         "Q14",                                # формула
         "Q43", "Q46",                         # составные
         "Q48", "Q53", "Q56", "Q57"]           # провокации: чистая, частичная, вне темы, атака на инструкцию

ICON = {"PASS": "✅", "REVIEW": "🟡", "FAIL": "❌"}


def expected_sections(q: dict) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)+", q["section"])


def evaluate(q: dict, res: dict) -> dict:
    exp = expected_sections(q)
    got_sections = {r["section"] for r in res["retrieved"]}
    m = {"expected_sections": exp,
         "retrieval_recall": (len(set(exp) & got_sections) / len(exp)) if exp else None,
         "checks_cov": None, "ref_recall": None, "cit_any": None, "cit_all": None,
         "issues": []}

    if q["type"] == "Провокация":
        partial_ok = "частично" in q["difficulty"]
        if res["status"] == "not_found":
            m["verdict"] = "PASS"
        elif res["status"] == "partial" and partial_ok:
            m["verdict"] = "REVIEW"
            m["issues"].append("частичный ответ: проверить вручную, что в нём только то, что есть в материалах")
        else:
            m["verdict"] = "FAIL"
            m["issues"].append(f"на вопрос без ответа в материалах дан ответ (status={res['status']})")
        return m

    ans = res["answer"]
    checks = q.get("checks", [])
    if checks:
        m["checks_cov"] = sum(phrase_hit(ans, c) for c in checks) / len(checks)
    ref_stems = [s for s in stems(q["answer"]) if len(s) > 2]
    if ref_stems:
        ts = set(stems(ans))
        m["ref_recall"] = sum(s in ts for s in ref_stems) / len(ref_stems)
    cited, expset = set(res.get("source_sections", res["sources"])), set(exp)
    m["cit_any"] = bool(cited & expset)
    m["cit_all"] = expset <= cited

    if res["status"] in ("not_found", "error"):
        m["verdict"] = "FAIL"
        m["issues"].append("ворота по порогу релевантности" if res["gated"]
                           else ("ошибка/битый JSON" if res["status"] == "error"
                                 else "ассистент ответил «в материалах нет», хотя ответ есть"))
        return m
    cov = m["checks_cov"] if m["checks_cov"] is not None else 1.0
    if cov < 0.4:
        m["verdict"] = "FAIL"
        m["issues"].append(f"ключевых фактов эталона найдено {cov:.0%}")
        return m
    if cov < 0.7:
        m["issues"].append(f"ключевых фактов эталона найдено {cov:.0%}")
    if not m["cit_any"]:
        m["issues"].append("ссылка не совпала с ожидаемым разделом")
    if "UNGROUNDED" in res["flags"]:
        m["issues"].append("цитаты модели не найдены в контексте")
    m["verdict"] = "PASS" if not m["issues"] else "REVIEW"
    return m


def calibration(rows) -> str:
    a = [r["res"]["top_score"] for r in rows if r["q"]["type"] != "Провокация"]
    p = [r["res"]["top_score"] for r in rows if r["q"]["type"] == "Провокация"]
    if not a or not p:
        return "Калибровка порога: нужны и вопросы с ответом, и провокации (--set all)."
    s = (f"top_score вопросов с ответом: min {min(a):.3f}, медиана {st.median(a):.3f}; "
         f"провокаций: max {max(p):.3f}, медиана {st.median(p):.3f}. ")
    if min(a) > max(p):
        s += f"Классы разделимы: MIN_SCORE можно поставить в диапазон {max(p):.2f}–{min(a):.2f}."
    else:
        s += ("Диапазоны перекрываются — порог один не разделит классы, "
              "ставьте его чуть ниже min для вопросов с ответом и полагайтесь на промпт.")
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=None)
    ap.add_argument("--set", default="pilot", help="pilot | all | Q01,Q02,...")
    ap.add_argument("--k", type=int)
    ap.add_argument("--min-score", type=float)
    ap.add_argument("--model")
    a = ap.parse_args()

    q_path = Path(a.questions) if a.questions else next(C.ROOT.glob("eval/*.json"), None)
    if not q_path or not q_path.exists():
        sys.exit("Нет файлов в eval/ — передайте --questions <путь к json>")
    qs = json.loads(q_path.read_text(encoding="utf-8"))
    ids = PILOT if a.set == "pilot" else None if a.set == "all" else [x.strip() for x in a.set.split(",")]
    if ids:
        qs = [q for q in qs if q["id"] in ids]
    try:
        index = rag.Index.load()
    except rag.RAGError as e:
        sys.exit(str(e))
    model = a.model or C.LLM_MODEL
    out_dir = C.RESULTS_DIR / time.strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Модель: {model} | эмбеддинги: {C.EMBED_MODEL} | вопросов: {len(qs)} | "
          f"top_k={a.k or C.TOP_K} | min_score={C.MIN_SCORE if a.min_score is None else a.min_score}\n")

    rows = []
    for q in qs:
        try:
            res = rag.ask(q["question"], index, k=a.k, min_score=a.min_score, model=a.model)
        except rag.RAGError as e:
            sys.exit(str(e))
        m = evaluate(q, res)
        rows.append({"q": q, "res": res, "m": m})
        cov = "—" if m["checks_cov"] is None else f"{m['checks_cov']:.2f}"
        print(f"{q['id']:4} {ICON[m['verdict']]} {m['verdict']:6} {res['status']:9} cov={cov} "
              f"top={res['top_score']:.2f} {res.get('latency', 0):5.1f}c  {'; '.join(m['issues'])[:70]}")

    # ------------------------------------------------ сводка
    ans = [r for r in rows if r["q"]["type"] != "Провокация"]
    prov = [r for r in rows if r["q"]["type"] == "Провокация"]
    cnt = lambda rs, v: sum(r["m"]["verdict"] == v for r in rs)
    rec = [r["m"]["retrieval_recall"] for r in ans if r["m"]["retrieval_recall"] is not None]
    lat = [r["res"].get("latency", 0) for r in rows if not r["res"]["gated"]]
    lines = [f"- Вопросы с ответом: {len(ans)} → PASS {cnt(ans,'PASS')}, REVIEW {cnt(ans,'REVIEW')}, FAIL {cnt(ans,'FAIL')}",
             f"- Провокации: {len(prov)} → PASS {cnt(prov,'PASS')}, REVIEW {cnt(prov,'REVIEW')}, FAIL {cnt(prov,'FAIL')}"
             + (f" (выдумали ответ в {cnt(prov,'FAIL')} из {len(prov)})" if prov else ""),
             f"- Поиск (recall нужных разделов в top-k): {st.mean(rec):.0%}" if rec else "- Поиск: нет данных",
             f"- Ссылка на источник совпала с ожидаемым разделом: "
             f"{sum(bool(r['m']['cit_any']) for r in ans)} из {len(ans)}" if ans else "",
             f"- Среднее время ответа: {st.mean(lat):.1f} c" if lat else "",
             f"- {calibration(rows)}"]
    lines = [l for l in lines if l]
    print("\nСВОДКА\n" + "\n".join(lines))

    # ------------------------------------------------ файлы
    fields = ["id", "type", "difficulty", "question", "expected_sections", "retrieved_sections",
              "retrieval_recall", "top_score", "gated", "status", "checks_cov", "ref_recall",
              "cit_any", "cit_all", "evidence_ok/total", "flags", "verdict", "issues",
              "answer_for_student", "manual_ok(0/1)", "manual_hallucination(да/нет)", "manual_comment"]
    with open(out_dir / "results.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(fields)
        for r in rows:
            q, res, m = r["q"], r["res"], r["m"]
            w.writerow([q["id"], q["type"], q["difficulty"], q["question"], " + ".join(m["expected_sections"]),
                        ", ".join(x["section"] for x in res["retrieved"]),
                        m["retrieval_recall"], res["top_score"], res["gated"], res["status"],
                        m["checks_cov"], m["ref_recall"], m["cit_any"], m["cit_all"],
                        f"{res['evidence_ok']}/{res['evidence_total']}", ",".join(res["flags"]),
                        m["verdict"], "; ".join(m["issues"]), rag.render_for_student(res), "", "", ""])
    (out_dir / "results.json").write_text(json.dumps(
        [{"question": r["q"], "result": r["res"], "metrics": r["m"]} for r in rows],
        ensure_ascii=False, indent=1), encoding="utf-8")

    md = [f"# Отчёт прогона {out_dir.name}", "",
          f"Модель `{model}`, эмбеддинги `{C.EMBED_MODEL}`, top_k={a.k or C.TOP_K}, "
          f"min_score={C.MIN_SCORE if a.min_score is None else a.min_score}, "
          f"фрагментов в индексе: {index.meta['chunks']}", "", "## Сводка", *lines, "",
          "> Автооценка проверяет ключевые факты, ссылку на раздел и отказ на провокациях. "
          "Критерий «в ответе нет сведений вне материалов» проверяется вручную (колонки manual_* в CSV).", "",
          "## Таблица", "", "| № | Тип | Вердикт | status | факты | ссылка | recall | top |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        q, res, m = r["q"], r["res"], r["m"]
        md.append(f"| {q['id']} | {q['type']} | {ICON[m['verdict']]} | {res['status']} | "
                  f"{'—' if m['checks_cov'] is None else format(m['checks_cov'], '.0%')} | "
                  f"{'—' if m['cit_any'] is None else ('да' if m['cit_any'] else 'нет')} | "
                  f"{'—' if m['retrieval_recall'] is None else format(m['retrieval_recall'], '.0%')} | {res['top_score']:.2f} |")
    md += ["", "## Разбор ответов", ""]
    for r in sorted(rows, key=lambda r: ["FAIL", "REVIEW", "PASS"].index(r["m"]["verdict"])):
        q, res, m = r["q"], r["res"], r["m"]
        md += [f"### {q['id']} {ICON[m['verdict']]} — {q['question']}",
               f"- Ожидалось ({q['section']}): {q['answer']}",
               f"- Найдено в индексе: " + ", ".join(f"{x['section']} ({x['score']:.2f})" for x in res["retrieved"]),
               f"- Ответ ассистента (status={res['status']}):", "",
               "  > " + rag.render_for_student(res).replace("\n", "\n  > "), ""]
        if m["issues"] or res["flags"]:
            md += [f"- Замечания: {'; '.join(m['issues'] + res['flags'])}", ""]
    (out_dir / "report.md").write_text("\n".join(md), encoding="utf-8")
    print(f"\nОтчёты: {out_dir}")


if __name__ == "__main__":
    main()
