"""Один вопрос или интерактивный режим.
python ask.py "Какие бывают типы признаков?" --debug
python ask.py            # диалог; пустая строка — выход
"""
import argparse

import rag

p = argparse.ArgumentParser()
p.add_argument("question", nargs="?")
p.add_argument("--debug", action="store_true", help="показать найденные фрагменты и сырой статус")
p.add_argument("--k", type=int)
p.add_argument("--min-score", type=float)
a = p.parse_args()

index = rag.Index.load()


def run(q: str):
    res = rag.ask(q, index, k=a.k, min_score=a.min_score)
    if a.debug:
        print("\n— найдено:")
        for r in res["retrieved"]:
            print(f"   {r['score']:.3f}  {r['ref']}")
        print(f"— status={res['status']} gated={res['gated']} flags={res['flags']} "
              f"цитаты {res['evidence_ok']}/{res['evidence_total']}  {res.get('latency', 0)} c")
    print("\n" + rag.render_for_student(res) + "\n")


if a.question:
    run(a.question)
else:
    while (q := input("Вопрос> ").strip()):
        run(q)
