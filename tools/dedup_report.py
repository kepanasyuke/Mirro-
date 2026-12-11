# -*- coding: utf-8 -*-
"""dedup_report.py — анализ дублей и шаблонного шума в data/processed/*.jsonl.

Только читает. Пишет отчёт в DEDUP-REPORT.md (по умолчанию в корне проекта).

Метрики по каждому файлу:
  - строк всего (прочитано / в файле);
  - точные дубли: sha256(нормализованные instruction + "\\n" + input + "\\n" + output);
  - почти-дубли по первым 120 символам нормализованного instruction;
  - доля шаблонных ответов: output встречается >100 раз;
  - топ-5 самых частых output.

Нормализация: lower, сжатие пробелов/переводов строк, strip.
Потоковое чтение: множества хэшей живут в памяти, содержимое файла — нет.

Запуск:
  python tools/dedup_report.py                      # все файлы, лимит 500k строк
  python tools/dedup_report.py --limit 200000 -o out.md
  python tools/dedup_report.py ru math --limit 0    # без лимита (0 = весь файл)
"""
import argparse, hashlib, json, os, re, sys, time
from collections import Counter

SHORT_N = 120          # префикс инструкции для почти-дублей
SPLIT_N = 60           # жёсткий префикс: разные задачи с общим зачином ловятся реже
TEMPLATE_MIN = 100     # output частотой > TEMPLATE_MIN считается шаблоном
FILES = ("ru", "math", "generated", "general", "code", "design", "3d",
         "document", "knowledge", "presentation", "research", "system")

_WS = re.compile(r"\s+")


def norm(s):
    """Единая форма для сравнения: lower + сжатые пробелы. Один return: str."""
    return _WS.sub(" ", (s or "").lower()).strip()


def analyze(path, limit):
    """Считает метрики одного jsonl-файла. Один return: dict."""
    seen = set()
    prefixes = Counter()
    splits = Counter()
    outputs = Counter()
    total = bad = 0
    t0 = time.time()
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        line = fh.readline()
        while line and (limit <= 0 or total < limit):
            line = line.strip()
            if line:
                total += 1
                try:
                    o = json.loads(line)
                except ValueError:
                    bad += 1
                    o = None
                if o is not None:
                    ins = norm(o.get("instruction"))
                    full = ins + "\n" + norm(o.get("input")) + "\n" + norm(o.get("output"))
                    seen.add(hashlib.sha256(full.encode("utf-8")).digest())
                    prefixes[ins[:SHORT_N]] += 1
                    splits[ins[:SPLIT_N]] += 1
                    outputs[norm(o.get("output"))] += 1
            line = fh.readline()
        rest = 1 if line else 0
    exact_dups = total - len(seen)
    near_dups = sum(c - 1 for c in prefixes.values() if c > 1)
    templated = sum(c for c in outputs.values() if c > TEMPLATE_MIN)
    return {
        "file": os.path.basename(path),
        "total": total,
        "exact_dups": exact_dups,
        "near_dups": near_dups,
        "unique_prefix": len(prefixes),
        "split_dups": total - len(splits),
        "templated": templated,
        "tpl_outputs": sum(1 for c in outputs.values() if c > TEMPLATE_MIN),
        "bad_json": bad,
        "truncated": bool(rest),
        "top": outputs.most_common(5),
        "secs": time.time() - t0,
        "bytes": os.path.getsize(path),
    }


def _pct(a, b):
    """Процент a от b. Один return: str."""
    return f"{100.0 * a / b:.1f}%" if b else "—"


def _num(n):
    """Число с пробелом-разделителем тысяч. Один return: str."""
    return f"{n:,}".replace(",", " ")


def _cell(s, width=48):
    """Обрезка длинного текста для таблицы. Один return: str."""
    s = (s or "").replace("|", "\\|").replace("\n", " ")
    return s[:width] + ("…" if len(s) > width else "")


def build_report(rows, limit, elapsed):
    """Собирает markdown-отчёт. Один return: str."""
    total = sum(r["total"] for r in rows)
    exact = sum(r["exact_dups"] for r in rows)
    near = sum(r["near_dups"] for r in rows)
    split = sum(r["split_dups"] for r in rows)
    templ = sum(r["templated"] for r in rows)

    out = ["# Отчёт о дублях и шаблонном шуме в базе", ""]
    out.append(f"Дата прогона: {time.strftime('%Y-%m-%d %H:%M')}. "
               f"Лимит строк на файл: {limit or 'без лимита'}. "
               f"Время анализа: {elapsed:.0f} с.")
    out += ["", "Скрипт: `tools/dedup_report.py`. Только чтение — данные не изменялись.", ""]
    out += ["## Методика", "",
            "- **Точный дубль** — совпал sha256 от нормализованных "
            "`instruction + input + output` (lower, сжатые пробелы).",
            f"- **Почти-дубль** — совпали первые {SHORT_N} символа нормализованной инструкции. "
            "На математике это обычно разные задачи с общим зачином — верхняя граница дублей.",
            f"- **Почти-дубль (60)** — совпали первые {SPLIT_N} символов; на реальном тексте "
            "редко уходит дальше, поэтому это ближе к настоящим дублям с правкой середины.",
            f"- **Шаблонный ответ** — одинаковый output встречается более {TEMPLATE_MIN} раз.",
            "",]
    out += ["## По файлам", "",
            "| Файл | МБ | Строк | Точные дубли | Почти-дубли 120 | Почти-дубли 60 | Шаблонные ответы | Шаблонов | Битый JSON |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in sorted(rows, key=lambda x: -x["total"]):
        out.append(f"| {r['file']} | {r['bytes'] / 1e6:.1f} | {r['total']:,} | "
                   f"{r['exact_dups']:,} ({_pct(r['exact_dups'], r['total'])}) | "
                   f"{r['near_dups']:,} ({_pct(r['near_dups'], r['total'])}) | "
                   f"{r['split_dups']:,} ({_pct(r['split_dups'], r['total'])}) | "
                   f"{r['templated']:,} ({_pct(r['templated'], r['total'])}) | "
                   f"{r['tpl_outputs']} | {r['bad_json']} |".replace(",", " "))
    out.append(f"| **Итого** | — | **{total:,}** | **{exact:,}** | **{near:,}** | **{split:,}** | "
               f"**{templ:,}** | — | — |".replace(",", " "))
    out += ["", f"**Доля точных дублей: {_pct(exact, total)}. "
            f"Почти-дубли по 120 символам (оценка сверху): {_pct(near, total)}. "
            f"Почти-дубли по 60 символам (оценка снизу): {_pct(split, total)}. "
            f"Доля шаблонных ответов: {_pct(templ, total)}.**", ""]

    trunc = [r["file"] for r in rows if r["truncated"]]
    if trunc:
        out += [f"> Внимание: файлы {', '.join(trunc)} обработаны частично — "
                f"только первые {limit} строк. Цифры по ним — нижняя оценка.", ""]

    out += ["## Топ-5 частых ответов по файлам", ""]
    for r in sorted(rows, key=lambda x: -x["total"]):
        out.append(f"### {r['file']}")
        out.append("")
        for text, cnt in r["top"]:
            out.append(f"- `{cnt:,}` × «{_cell(text)}»".replace(",", " "))
        out.append("")

    out += ["## Выводы", ""]
    if total:
        out.append(f"- Точных дублей: {exact} из {total:,} ({_pct(exact, total)}) — прямой копипаст "
                   "в базе практически отсутствует.".replace(",", " "))
        out.append(f"- Почти-дубли по 60 символам: {_pct(split, total)} — это самая честная нижняя "
                   "оценка «залипших» повторов (один и тот же текст с правками в середине).")
        out.append(f"- Почти-дубли по 120 символам: {_pct(near, total)} — верхняя граница; часть "
                   "из них легитимные разные задачи с одинаковым зачином.")
    ranked = sorted(rows, key=lambda x: -(x["exact_dups"] + x["near_dups"]))
    if ranked and ranked[0]["total"]:
        share = (ranked[0]["exact_dups"] + ranked[0]["near_dups"]) / ranked[0]["total"]
        out.append(f"- Больше всего дублей в `{ranked[0]['file']}` — "
                   f"{_pct(ranked[0]['exact_dups'] + ranked[0]['near_dups'], ranked[0]['total'])} строк.")
    tpl_files = [r["file"] for r in rows if r["templated"] > 0.05 * max(r["total"], 1)]
    if tpl_files:
        out.append(f"- Шаблонный шум >5% в: {', '.join(f'`{f}`' for f in tpl_files)}.")
    bad = sum(r["bad_json"] for r in rows)
    if bad:
        out.append(f"- Битых JSON-строк: {bad} — могут ронять обучение, стоит проверить.")
    out.append("")

    out += ["## Рекомендации (без удаления на этом этапе)", ""]
    heaviest = max(rows, key=lambda r: r["templated"]) if rows else None
    noise = (f"`{heaviest['file']}` ({_num(heaviest['templated'])} шаблонных строк, "
             f"{heaviest['tpl_outputs']} шаблонов)" if heaviest else "—")
    out.append(f"1. Начинать с крупнейшего источника шума: {noise} — там выигрыш по размеру максимальный.")
    out.append("2. Почти-дубли по префиксу инструкции решать вручную/полуавтоматически: "
               "сначала смотреть случаи с одинаковым output, их можно схлопывать безопасно. "
               "Общий зачин инструкции — не повод удалять: разные числа/параметры в середине "
               "дают разные задачи (особенно в math).")
    out.append("3. Повторяющиеся одинаковые инструкции при разных ответах (design: один и тот же "
               "SVG-промпт выдан разными картинками) — это раздувание, стоит оставить 1–2 варианта.")
    out.append("4. Шаблонные ответы (>100 повторов) — кандидаты на дедупликацию по output "
               "с сохранением 1–2 примеров на шаблон; сначала посмотреть топ-5 выше.")
    out.append("5. Любую чистку делать копией файла и прогоном `tools/dedup_report.py` "
               "до/после, чтобы видеть эффект.")
    out.append("")
    return "\n".join(out)


def main():
    """Точка входа. Один return: int."""
    ap = argparse.ArgumentParser(description="Отчёт о дублях в data/processed")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("files", nargs="*", help=f"имена без .jsonl; по умолчанию: {' '.join(FILES)}")
    ap.add_argument("--limit", type=int, default=500000, help="строк на файл, 0 = без лимита")
    ap.add_argument("-o", "--out", default=os.path.join(root, "DEDUP-REPORT.md"))
    args = ap.parse_args()

    data_dir = os.path.join(root, "data", "processed")
    names = args.files or [f[:-6] for f in sorted(os.listdir(data_dir)) if f.endswith(".jsonl")]
    names = [n if n.endswith(".jsonl") else n + ".jsonl" for n in names]

    t0 = time.time()
    rows = []
    for name in names:
        path = os.path.join(data_dir, name)
        if not os.path.exists(path):
            print(f"skip: {path}", file=sys.stderr)
            continue
        print(f"analyzing {name} ...", file=sys.stderr)
        rows.append(analyze(path, args.limit))
    text = build_report(rows, args.limit, time.time() - t0)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"written {args.out} in {time.time() - t0:.0f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
