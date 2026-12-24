"""Exact calculations on CSV and Excel files. DuckDB computes, the model only chooses what to compute."""
import csv
import datetime
import io
import re
import tempfile
import threading
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

import export

EXCEL = {".xlsx", ".xls", ".xlsm", ".xlsb", ".ods"}
FILES = EXCEL | {".csv", ".tsv"}


def is_table(path):
    """A spreadsheet, or a text file with columns such as the French FEC."""
    if path.suffix.lower() in FILES:
        return True
    if path.suffix.lower() != ".txt" or not path.is_file():
        return False
    with open(path, "rb") as f:
        lines = f.read(20_000).split(b"\n")[:3]
    return any(len(lines) > 1 and lines[0].count(d) >= 2 and lines[0].count(d) == lines[1].count(d) for d in (b"\t", b"|", b";"))


MAX_ROWS = 60  # rows of a result given to the model
TOTAL_WORDS = re.compile(r"^\s*(sous[- ]?total|total|totaux|grand total|subtotal|report( à nouveau)?\s*$|à reporter|solde (initial|final|au))\b", re.I)


INCLUDED = "they ARE COUNTED unless the query excludes them"


class DataError(Exception):
    pass


# ---------- Reading values ----------

NUMBER = re.compile(r"^[+-]?(\d{1,3}(?:[ .,']\d{3})+|\d+)?(?:[.,]\d+)?$")


def strip_number(text):
    """'(1 234,50 €)' -> ('-1 234,50', '€'). Returns (None, None) when it is not a number."""
    t = re.sub(r"[   \s]+", " ", text).replace("−", "-").replace("’", "'").strip()
    unit = "".join(sorted(set(re.findall(r"€|\$|£|%|\bEUR\b|\bUSD\b|\bCHF\b|\bGBP\b", t, re.I)))).upper()
    t = re.sub(r"€|\$|£|%|\bEUR\b|\bUSD\b|\bCHF\b|\bGBP\b", "", t, flags=re.I).strip()
    if m := re.fullmatch(r"\((.+)\)", t):
        t = "-" + m[1].strip()
    if re.fullmatch(r"[^-]+-", t):
        t = "-" + t[:-1].strip()
    t = re.sub(r"^([+-]) ", r"\1", t)
    if not re.search(r"\d", t) or not NUMBER.match(t):
        return None, None
    return t, unit


def decimal_mark(texts):
    """Decimal separator used by a column: ',' or '.'. Second value: True when it is a guess."""
    votes, unsure = {",": 0, ".": 0}, False
    for t in texts:
        marks = re.findall(r"[.,]", t)
        if not marks:
            continue
        last = marks[-1]
        after = len(t) - t.rfind(last) - 1
        if len(set(marks)) == 2 or (marks.count(last) == 1 and after != 3):
            votes[last] += 1
        elif marks.count(last) > 1:
            votes["." if last == "," else ","] += 1
        else:
            unsure = True
    if votes[","] or votes["."]:
        return (",", votes["."] > 0) if votes[","] >= votes["."] else (".", votes[","] > 0)
    return ",", unsure


def to_decimal(text, mark):
    t = text.replace(" ", "").replace("'", "").replace("." if mark == "," else ",", "").replace(mark, ".")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


DATE = re.compile(r"^(\d{1,4})[/.-](\d{1,2})[/.-](\d{1,4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?.*)?$")


def to_date(text, month_first=False):
    if re.fullmatch(r"(19|20)\d{6}", text.strip()):  # 20261231
        text = f"{text.strip()[:4]}-{text.strip()[4:6]}-{text.strip()[6:]}"
    m = DATE.match(text.strip())
    if not m:
        return None
    a, b, c = int(m[1]), int(m[2]), int(m[3])
    if len(m[1]) == 4:
        y, mo, d = a, b, c
    elif len(m[3]) in (2, 4):
        y, mo, d = (c if c > 99 else 2000 + c), *((a, b) if month_first else (b, a))
    else:
        return None
    try:
        return datetime.date(y, mo, d)
    except ValueError:
        return None


# ---------- Reading files ----------

def read_csv(path):
    raw = path.read_bytes()
    for encoding in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise DataError("Unreadable text encoding.")
    best, score = None, (0, 0)
    for d in (";", "\t", ",", "|"):
        sizes = [len(r) for r in csv.reader(io.StringIO(text[:200_000], newline=""), delimiter=d) if any(r)][:200]
        usual = max(set(sizes), key=sizes.count) if sizes else 0
        s = (sizes.count(usual) / len(sizes) if usual > 1 else 0, usual)
        if s > score:
            best, score = d, s
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text, newline=""), delimiter=best or ",")], []


def read_excel(path, sheet):
    from python_calamine import CalamineError, load_workbook
    try:
        book = load_workbook(str(path))
        names = book.sheet_names
        if sheet and sheet not in names:
            raise DataError(f"Unknown sheet. Available: {', '.join(names)}")
        # Without a choice: the first sheet that contains something.
        for name in [sheet] if sheet else names:
            rows = book.get_sheet_by_name(name).to_python(skip_empty_area=False)
            if rows:
                break
    except (CalamineError, OSError) as e:
        raise DataError(f"This spreadsheet cannot be read (damaged or password protected): {e}")
    notes = [f"sheet '{name}' used; other sheets: {', '.join(n for n in names if n != name)}"] if len(names) > 1 else []

    def value(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, float):  # Excel stores 0.1 + 0.2 as 0.30000000000000004
            return Decimal(repr(round(v, 8)))
        if isinstance(v, int):
            return Decimal(v)
        if isinstance(v, datetime.datetime):
            return v.date()
        return v if isinstance(v, datetime.date) else str(v).strip()
    return [[value(v) for v in r] for r in rows], notes


def find_header(rows):
    """Skips the titles often placed above the real table."""
    widths = [sum(c != "" for c in r) for r in rows[:50]]
    need = max(widths) * 0.6
    for i, r in enumerate(rows[:50]):
        filled = [c for c in r if c != ""]
        if len(filled) >= max(1, need) and all(isinstance(c, str) and strip_number(c)[0] is None
                                              and not to_date(c) for c in filled):
            return i
    return None


def identifier(name, used):
    t = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\W+", "_", t).strip("_") or "column"
    t = "c_" + t if t[0].isdigit() else t
    base, n = t, 2
    while t in used:
        t, n = f"{base}_{n}", n + 1
    used.add(t)
    return t


def convert(values, lines, name):
    """Gives a column its type. Returns (type, values, notes, warnings)."""
    filled = [(v, n) for v, n in zip(values, lines) if v != ""]
    if not filled:
        return "VARCHAR", [None] * len(values), ["empty"], []
    texts = [v for v, _ in filled if isinstance(v, str)]
    notes, warnings = [], []

    if re.search("date", name) and all(re.fullmatch(r"(19|20)\d{6}", t) and to_date(t) for t in texts) and len(texts) == len(filled):
        return "DATE", [to_date(v) if v != "" else None for v in values], [], []
    if re.match(r"(n_|num_|numero_|no_)?(compte|comptenum|compauxnum|account|siret|siren|iban)(_number|_no|_num)?(_\d+)?$", name):
        return "VARCHAR", [None if v == "" else str(int(v) if isinstance(v, Decimal) and v == int(v) else v) for v in values], ["text (codes)"], []
    dates = sum(isinstance(v, datetime.date) or (isinstance(v, str) and bool(DATE.match(v))) for v, _ in filled)
    if dates >= 0.8 * len(filled):
        month_first = any((m := DATE.match(t)) and len(m[1]) < 3 and int(m[2]) > 12 for t in texts) and not any(
            (m := DATE.match(t)) and len(m[1]) < 3 and int(m[1]) > 12 for t in texts)
        short = [m for t in texts if (m := DATE.match(t)) and len(m[1]) < 3]
        if short and all(int(m[1]) <= 12 and int(m[2]) <= 12 for m in short) and any(m[1] != m[2] for m in short):
            month_first = export.region() == "us"
            warnings.append(f"column {name}: day and month cannot be told apart, read as "
                            f"{'month/day' if month_first else 'day/month'}/year. Check one date with the user")
        out = [v if isinstance(v, datetime.date) else to_date(v, month_first) if isinstance(v, str) else None
               for v in values]
        if month_first:
            notes.append("dates read as month/day/year")
        bad = [(v, n) for v, n, o in zip(values, lines, out) if v != "" and o is None]
        kind = "DATE"
    else:
        # Codes such as 01230 or a 14-digit SIRET are not quantities.
        if any(re.fullmatch(r"0\d+|\d{12,}", t.replace(" ", "")) for t in texts):
            return "VARCHAR", [None if v == "" else str(v) for v in values], ["text (codes)"], []
        parsed = {t: strip_number(t) for t in set(texts)}
        numbers = sum(not isinstance(v, (str, datetime.date)) or (isinstance(v, str) and parsed[v][0] is not None)
                      for v, _ in filled)
        if numbers < 0.8 * len(filled):
            if numbers >= 0.3 * len(filled):
                warnings.append(f"column {name}: mixes numbers and text, kept as text (cannot be summed)")
            return "VARCHAR", [None if v == "" else str(v) for v in values], [], warnings
        mark, guess = decimal_mark([p[0] for p in parsed.values() if p[0]])
        if guess:
            warnings.append(f"column {name}: thousands and decimal separators are ambiguous, '{mark}' was read as "
                            "the decimal mark. Check an amount with the user")
        units = {p[1] for p in parsed.values() if p[1]}
        if len(units) > 1:
            warnings.append(f"column {name}: several units mixed ({', '.join(sorted(units))}), do not sum them blindly")
        elif units:
            notes.append("percent: 20 means 20%" if units == {"%"} else f"in {units.pop()}")
        out = [None if v == "" or isinstance(v, datetime.date) else v if isinstance(v, Decimal)
               else to_decimal(parsed[v][0], mark) if parsed[v][0] else None for v in values]
        bad = [(v, n) for v, n, o in zip(values, lines, out) if v != "" and o is None]
        places = min(8, max((max(0, -o.normalize().as_tuple().exponent) for o in out if o is not None), default=0))
        if any(o is not None and abs(o) >= Decimal(10) ** (28 - places) for o in out):
            raise DataError(f"column {name}: numbers too large")
        kind = f"DECIMAL(28,{places})"
    if bad:
        shown = ", ".join(f"line {n}: '{str(v)[:30]}'" for v, n in bad[:5])
        warnings.append(f"column {name}: {len(bad)} unreadable value(s) IGNORED in calculations ({shown})")
    return kind, out, notes, warnings


def load(con, path, table, sheet=""):
    """Creates a typed table. Returns its description and the warnings."""
    if path.stat().st_size > 100_000_000:
        raise DataError("File too large (over 100 MB).")
    rows, notes = read_excel(path, sheet) if path.suffix.lower() in EXCEL else read_csv(path)
    if not any(any(c != "" for c in r) for r in rows):
        raise DataError("This file is empty.")
    head = find_header(rows)
    warnings = []
    if head is None:
        head, titles = -1, [f"col{i + 1}" for i in range(max(map(len, rows)))]
        warnings.append("no header line found: columns are named col1, col2…")
    else:
        titles = [str(c) for c in rows[head]]
        if head:
            notes.append(f"header found on line {head + 1}")
    body = [(n, r) for n, r in enumerate(rows[head + 1:], head + 2) if any(c != "" for c in r)]
    if not body:
        raise DataError("This table has a header but no rows.")
    width = max(len(titles), max(len(r) for _, r in body))
    if width > 200:
        raise DataError("Too many columns (over 200).")
    uneven = [n for n, r in body if len(r) > len(titles) and any(c != "" for c in r[len(titles):])]
    if uneven:
        warnings.append(f"{len(uneven)} line(s) have more cells than the header, e.g. line {uneven[0]}: "
                        "values may be shifted")
    titles += [""] * (width - len(titles))
    body = [(n, r + [""] * (width - len(r))) for n, r in body]
    lines = [n for n, _ in body]
    totals = [n for n, r in body if any(isinstance(c, str) and TOTAL_WORDS.match(c) for c in r)]
    if totals:
        warnings.append(f"line(s) {', '.join(map(str, totals[:10]))} look like totals or balances: {INCLUDED}. "
                        f"To exclude them: WHERE _line NOT IN ({', '.join(map(str, totals[:50]))})")
    counts = {}
    for n, r in body:
        counts.setdefault(tuple(r), []).append(n)
    same = [v for v in counts.values() if len(v) > 1]
    if same:
        extra = [n for v in same for n in v[1:]]
        warnings.append(f"{len(extra)} exact duplicate line(s), e.g. lines {' and '.join(map(str, same[0][:2]))}: "
                        f"{INCLUDED}. To count them once: WHERE _line NOT IN ({', '.join(map(str, extra[:50]))}). "
                        "Tell the user which choice you made")

    used, columns, described = {"_line"}, [("_line", "INTEGER", lines)], []
    for i, title in enumerate(titles):
        values = [r[i] for _, r in body]
        if not title and all(v == "" for v in values):
            continue
        name = identifier(title or f"col{i + 1}", used)
        kind, out, info, warn = convert(values, lines, name)
        columns.append((name, kind, out))
        warnings += warn
        label = {"V": "text", "D": "number" if kind.startswith("DECIMAL") else "date"}[kind[0]]
        sample = next((str(v) for v in out if v is not None), "")[:40]
        described.append(f"  {name} ({label}{', ' + ', '.join(info) if info else ''}) e.g. {sample}")

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "t.csv"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, quoting=csv.QUOTE_NOTNULL)
            w.writerows(zip(*(c[2] for c in columns)))
        spec = ", ".join(f"'{n}': '{k}'" for n, k, _ in columns)
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv(?, header=false, delim=',', quote='\"', "
                    f"escape='\"', parallel=false, nullstr='', allow_quoted_nulls=false, columns={{{spec}}})", [str(tmp)])
    count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    if count != len(body):
        raise DataError(f"Internal check failed: {count} rows loaded instead of {len(body)}.")
    text = f"table {table}: {path.name}, {count} rows" + (f" ({'; '.join(notes)})" if notes else "")
    return text + "\n" + "\n".join(described), [f"{table}: {w}" for w in warnings]


# ---------- Queries ----------

def show(v):
    if v is None:
        return ""
    if isinstance(v, Decimal):
        t = f"{v:f}"
        if "." in t:
            whole, cents = t.split(".")
            t = whole + "." + cents.rstrip("0").ljust(2, "0")
        return t
    if isinstance(v, float):
        t = f"{v:.6f}".rstrip("0").rstrip(".")
        return t + " (unrounded)" if len(t.partition(".")[2]) > 2 else t
    return " ".join(str(v).split())[:80]


results = {}  # results of the session, reusable in documents: number -> (column names, rows)
last = 0  # number of the last result; never reused, even in a resumed conversation
MAX_EXPORT = 300_000


def store(names, rows, limit=MAX_ROWS, title=""):
    """Numbers a result, so that files and documents can use it, and returns its text."""
    global last
    last += 1
    results[last] = list(names), list(rows)
    lines, size = [], 0
    for r in rows[:limit]:
        lines.append(" | ".join(show(v) for v in r))
        size += len(lines[-1])
        if size > 6000 and len(lines) >= 5:
            break
    if len(lines) < len(rows):
        # The totals are at the end: they must not disappear with the rows left out.
        end = [r for r in rows[max(len(lines), len(rows) - 3):] if any(isinstance(v, str) and TOTAL_WORDS.match(v) for v in r)]
        lines.append(f"… {len(rows)} rows in total, {len(lines)} shown")
        lines += [" | ".join(show(v) for v in r) for r in end]
    return f"RESULT {last}\n" + (f"{title}\n" if title else "") + "\n".join([" | ".join(names), *lines])


def query(paths, sql="", sheet=""):
    """Runs one SELECT on the files, as tables data, data2, data3…"""
    import duckdb
    con = duckdb.connect(config={"python_enable_replacements": "false"})
    try:
        con.execute("SET autoinstall_known_extensions=false; SET autoload_known_extensions=false; "
                    "SET memory_limit='2GB'")
        described, warnings = [], []
        for i, p in enumerate(paths):
            text, warn = load(con, p, "data" if i == 0 else f"data{i + 1}", sheet if i == 0 else "")
            described.append(text)
            warnings += warn
        # From here on, the query can touch neither files, network nor settings.
        con.execute("SET enable_external_access=false; SET lock_configuration=true")
        if sql.strip() and not re.search(r"\b_line\b|\bdistinct\b", sql, re.I):
            warnings = [w.replace(INCLUDED, "they ARE COUNTED in this result") for w in warnings]
        alert = "".join(f"\nWARNING {w}" for w in warnings)
        if not sql.strip():
            return "\n".join(described) + "\n  _line = line number in the file. One row = one record: use count(*)" + alert
        try:
            statements = duckdb.extract_statements(sql)
        except duckdb.Error as e:
            raise DataError(f"SQL error: {e}")
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise DataError("Only one SELECT query is allowed.")
        timer = threading.Timer(30, con.interrupt)
        timer.start()
        try:
            cursor = con.execute(statements[0])
            names = [d[0] for d in cursor.description]
            rows = cursor.fetchmany(MAX_EXPORT + 1)
        except duckdb.InterruptException:
            raise DataError("Query stopped after 30 s.")
        except duckdb.Error as e:
            raise DataError(f"SQL error: {str(e)[:600]}" + ("\n" + "\n".join(described) if described else ""))
        finally:
            timer.cancel()
        if len(rows) > MAX_EXPORT:
            raise DataError(f"Result too large (over {MAX_EXPORT:,} rows): filter or aggregate.")
        return store(names, rows) + alert
    finally:
        con.close()


# ---------- Check of the figures in an answer ----------

AMOUNT = re.compile(r"(?<![\w.,/-])-?\d{1,3}(?:[   ]\d{3})+(?:,\d+)?|(?<![\w.,/-])-?\d+(?:[.,]\d+)+|(?<![\w.,/-])-?\d{4,}")


def amounts(text):
    """Figures that look like calculated amounts: decimals, or 1,000 and more (years and dates excluded)."""
    found = {}
    for m in AMOUNT.finditer(text):
        t = m[0]
        if re.match(r"[/-]\d", text[m.end():m.end() + 2]) or re.fullmatch(r"(19|20)\d\d", t):
            continue
        t = re.sub(r"[   ]", " ", t)
        mark, _ = decimal_mark([t])
        if t.count(".") == 1 and "," not in t:
            mark = "."
        v = to_decimal(t, mark)
        if v is not None:
            found[abs(v)] = t
    return found


def sources(messages):
    """Texts an answer can take its figures from: requests, tool results, and rates used in the queries."""
    messages = list(messages)
    found = [m["content"] for m in messages if m["role"] in ("tool", "user")]
    for m in messages:
        for c in m.get("tool_calls", []):
            args = c["function"].get("arguments") or {}
            sql = str(args.get("sql", ""))
            found += [n for n in re.findall(r"\d+(?:\.\d+)?", sql) if Decimal(n) <= 100]
            if c["function"].get("name") in ("Accounting", "Tax"):
                found.append(str([v for k, v in args.items() if k not in ("paths", "path")]))
    return found


MONEY = re.compile(r"[€$£¥₹₩₽₺₪₫₦฿]|\b(euros?|dollars?|pounds?|francs?|yens?|yuans?|roubles?|rubles?|rupees?|roupies?|reais|real|pesos?|dinars?|dirhams?|"
                   r"riyals?|kron[eo]r?|zloty|lira|won|rand|usd|eur|gbp|jpy|cny|inr|cad|aud|nzd|chf|brl|mxn|sek|nok|dkk|pln|czk|kwd|aed|sar|mad|tnd|xof|xaf|"
                   r"zar|krw|sgd|hkd|try|円|元|원|руб)\b|[円元원]", re.I)


def asks_calculation(text):
    """The request gives a percentage or amounts to work on: its answer must not be mental arithmetic."""
    numbers = re.findall(r"\d+(?:[\s.,'\u00a0\u202f]\d+)*", text)
    return len(numbers) >= 2 and bool(re.search(r"\d\s*[%％]", text) or MONEY.search(text))


def used(messages):
    messages = list(messages)
    asked = next((m["content"] for m in reversed(messages) if m["role"] == "user" and not m["content"].startswith("[Automatic check]")), "")
    return asks_calculation(asked) or any(m.get("tool_name") in ("Data", "Accounting", "Tax") for m in messages)


def redo(amounts):
    """Message sent back to the model when it states figures it did not calculate."""
    return (f"[Automatic check] These amounts come from no calculation or file: {' · '.join(amounts[:8])}. "
            "Do not keep them. Do the calculation with the Data, Accounting or Tax tool, then give the complete corrected answer again, "
            "in the same language as before.")


def unverified(answer, sources):
    """Amounts in the answer found in no tool result or request, even rounded."""
    known = set()
    for s in sources:
        known |= set(amounts(s)) | {abs(Decimal(n)) for n in re.findall(r"\d+(?:\.\d+)?", s)}
    rounded = {round(k, d) for k in known for d in (0, 1, 2)}

    def whole(t):
        """12,345 or 12.345 can also be twelve thousand, depending on the language."""
        return Decimal(re.sub(r"\D", "", t)) if re.fullmatch(r"-?\d{1,3}[.,]\d{3}", t) else None
    return [t for v, t in amounts(answer).items() if not {v, whole(t)} & (known | rounded)]
