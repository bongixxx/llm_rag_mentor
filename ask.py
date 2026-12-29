"""Один вопрос или интерактивный режим с локальной историей диалогов.

Примеры:
  python ask.py "Сколько длится лабораторная работа 1?" --debug
  python ask.py                  # новая сессия диалога; пустая строка — выход
  python ask.py --continue       # продолжить последнюю сессию
  python ask.py --session ID     # продолжить указанную сессию
  python ask.py --list           # список сохранённых сессий
  python ask.py --show ID        # показать сессию в Markdown
"""
import argparse
import sys

import rag
from history import ChatHistory
from mentor import Mentor


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("question", nargs="?")
    p.add_argument("--debug", action="store_true", help="показать найденные фрагменты и сырой статус")
    p.add_argument("--k", type=int)
    p.add_argument("--min-score", type=float)
    p.add_argument("--session", help="ID сессии для продолжения")
    p.add_argument("--continue", dest="cont", action="store_true", help="продолжить последнюю сессию")
    p.add_argument("--list", action="store_true", help="показать список сессий")
    p.add_argument("--show", help="вывести историю указанной сессии в Markdown")
    p.add_argument("--no-save", action="store_true", help="не сохранять вопрос и ответ в историю")
    a = p.parse_args()

    if a.list:
        with ChatHistory() as hist:
            sessions = hist.list_sessions()
        if not sessions:
            print("Сохранённых сессий пока нет.")
            return 0
        for s in sessions:
            title = s["title"] or "(без названия)"
            print(f"{s['id']}  [{s['message_count']:2} сообщ.]  {s['updated_at']}  {title}")
        return 0

    if a.show:
        with ChatHistory() as hist:
            try:
                print(hist.export_markdown(a.show))
            except KeyError as e:
                sys.exit(str(e))
        return 0

    try:
        mentor = Mentor()
    except rag.RAGError as e:
        sys.exit(str(e))

    with mentor.history:
        sid = a.session
        if not sid and a.cont:
            sid = mentor.history.last_session_id()
        if not sid and not a.no_save:
            sid = mentor.new_session()

        def run(q: str):
            try:
                out = mentor.ask(q, session_id=sid, save=not a.no_save, k=a.k, min_score=a.min_score)
            except rag.RAGError as e:
                sys.exit(str(e))
            res = out["result"]
            if a.debug:
                print("\n— найдено:")
                for r in res["retrieved"]:
                    print(f"   {r['score']:.3f}  {r['ref']}")
                print(f"— status={res['status']} gated={res['gated']} flags={res['flags']} "
                      f"цитаты {res['evidence_ok']}/{res['evidence_total']}  {res.get('latency', 0)} c")
            print("\n" + out["text"] + "\n")

        if a.question:
            run(a.question)
        else:
            if sid:
                print(f"Сессия: {sid}")
            while (q := input("Вопрос> ").strip()):
                run(q)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
