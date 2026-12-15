"""Taxes, charges and payroll of any country, in any currency: the rules come from the user, the arithmetic is done here.

Rules are lines "name = formula", computed in order, in exact decimals. No rate is built in: laws change every year.

    allowance = 12570                       # 2026-27, gov.uk
    taxable   = max(0, salary - allowance)
    tax       = round(brackets(taxable, {37700: 20%, 125140: 40%, above: 45%}))
    net       = salary - tax
"""
import ast
import datetime
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal, DecimalException, localcontext

import data

MAX_RULES = 200
# Decimals of the currencies that do not have two (ISO 4217).
DECIMALS = {**dict.fromkeys("BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split(), 0),
            **dict.fromkeys("BHD IQD JOD KWD LYD OMR TND".split(), 3), "CLF": 4, "UYW": 4}
RATE = re.compile(r"rate|ratio|percent|pct|taux|quote|satz|tasa|share")  # shown with all their decimals, not as money
FUNCTIONS = {"min", "max", "abs", "round", "round_even", "floor", "ceil", "brackets", "whole", "pick"}


class TaxError(data.DataError):
    pass


def slug(name):
    return data.identifier(name, set())


def parse(rules):
    """Text -> [(name, formula tree, source, comment)]."""
    if not isinstance(rules, str):
        rules = "\n".join(map(str, rules or []))
    out, names = [], set()
    for line in re.split(r"[\n;]", rules):
        code, _, comment = line.partition("#")
        if not code.strip():
            continue
        label, equal, formula = code.partition("=")
        if not equal or formula.startswith("="):
            raise TaxError(f"Each rule is 'name = formula', not {code.strip()!r}.")
        if re.search(r"(?<![\w.])\d{1,3}(,\d{3})+(?![\d.]*\w)", formula):
            raise TaxError(f"In {code.strip()!r}: write numbers without thousands separators (12570, not 12,570), and a space after the commas of a list.")
        name = slug(label)
        if name in names:
            raise TaxError(f"{name} is defined twice: give each step its own name.")
        if name in FUNCTIONS | {"above"}:
            raise TaxError(f"{name} is the name of a function: choose another name.")
        names.add(name)
        source = formula.strip()
        formula = re.sub(r"(\d[\d_]*(?:\.\d+)?)\s*%(?!\s*[\w(])", r"(\1/100)", source)
        try:
            tree = ast.parse(formula, mode="eval").body
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            raise TaxError(f"Formula not understood: {code.strip()!r}. Example: tax = brackets(taxable, {{37700: 20%, above: 40%}})") from None
        out.append((name, tree, formula, source, comment.strip()))
    if not out:
        raise TaxError("No rules. Give lines such as: tax = 20% * profit")
    if len(out) > MAX_RULES:
        raise TaxError(f"Too many rules (over {MAX_RULES}).")
    return out


class Sheet:
    """Computes formulas. Only arithmetic, comparisons and the functions below exist: nothing else can be run."""
    def __init__(self, values, places):
        self.values, self.unit, self.slices = values, Decimal(1).scaleb(-places), []

    def number(self, node):
        v = self.value(node)
        if isinstance(v, bool) or not isinstance(v, Decimal):
            raise TaxError(f"a number is expected in {ast.get_source_segment(self.source, node)!r}")
        return v

    def value(self, node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float, str)):
                raise TaxError("unknown value")
            return node.value if isinstance(node.value, str) else Decimal(ast.get_source_segment(self.source, node).replace("_", "")) \
                if isinstance(node.value, float) else Decimal(node.value)
        if isinstance(node, ast.Name):
            name = slug(node.id)
            if name not in self.values:
                raise TaxError(f"{name} is unknown. Known here: {', '.join(self.values) or 'nothing'}. Ask the user for what is missing, never guess it")
            if self.values[name] is None:
                raise TaxError(f"{name} is empty")
            return self.values[name]
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return not self.value(node.operand)
            v = self.number(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp):
            a, b = self.number(node.left), self.number(node.right)
            kind = type(node.op)
            if kind is ast.Pow and abs(b) > 1000:
                raise TaxError("exponent too large")
            if kind in (ast.Div, ast.FloorDiv, ast.Mod) and not b:
                raise TaxError(f"division by zero in {ast.get_source_segment(self.source, node)!r}")
            table = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b, ast.Pow: lambda: a ** b,
                     ast.FloorDiv: lambda: (a / b).to_integral_value(ROUND_FLOOR), ast.Mod: lambda: a - b * (a / b).to_integral_value(ROUND_FLOOR)}
            if kind in table:
                return table[kind]()
        if isinstance(node, ast.BoolOp):
            results = (bool(self.value(v)) for v in node.values)
            return all(results) if isinstance(node.op, ast.And) else any(results)
        if isinstance(node, ast.Compare):
            a = self.value(node.left)
            for op, right in zip(node.ops, node.comparators):
                b = self.value(right)
                if isinstance(a, str) and isinstance(b, str):
                    a, b = a.strip().casefold(), b.strip().casefold()
                elif type(a) is not type(b):
                    raise TaxError(f"cannot compare {a!s} with {b!s}")
                compare = {ast.Lt: a < b, ast.LtE: a <= b, ast.Gt: a > b, ast.GtE: a >= b, ast.Eq: a == b, ast.NotEq: a != b}
                if type(op) not in compare:
                    raise TaxError("unknown comparison")
                if not compare[type(op)]:
                    return False
                a = b
            return True
        if isinstance(node, ast.IfExp):
            return self.value(node.body if self.value(node.test) else node.orelse)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.lower() in FUNCTIONS and not node.keywords:
            return self.function(node.func.id.lower(), node.args)
        raise TaxError(f"{ast.get_source_segment(self.source, node)!r} is not allowed. Functions: {', '.join(sorted(FUNCTIONS))}; also + - * / ** and a if b else c")

    def function(self, name, args):
        if name in ("min", "max"):
            if len(args) < 2:
                raise TaxError(f"{name} needs two values or more")
            return (min if name == "min" else max)(map(self.number, args))
        if name in ("brackets", "whole", "pick"):
            if len(args) != 2 or not isinstance(args[1], ast.Dict) or not args[1].keys or None in args[1].keys:
                raise TaxError(f"{name} needs a value and a table: {name}(x, " + ("{\"USD\": 0.92, \"EUR\": 1})" if name == "pick" else "{11600: 10%, 47150: 12%, above: 22%})"))
            return self.pick(*args) if name == "pick" else self.scale(name, *args)
        if name == "abs":
            if len(args) != 1:
                raise TaxError("abs needs one value")
            return abs(self.number(args[0]))
        if len(args) not in (1, 2):
            raise TaxError(f"{name} needs a value, and possibly a precision: {name}(x, 0.05)")
        x, step = self.number(args[0]), self.unit if name.startswith("round") else Decimal(1)
        if len(args) == 2:
            step = self.number(args[1])
            if name.startswith("round") and step == step.to_integral_value() and -12 <= step <= 12:
                step = Decimal(1).scaleb(-int(step))  # like everywhere else: round(x, 2) keeps two decimals
            elif step <= 0 or 1 < step < 10:
                raise TaxError(f"{name}(x, {step}) is ambiguous. {name}(x): whole units; {name}(x, 0.01): cents; {name}(x, 100): hundreds")
        mode = {"round": ROUND_HALF_UP, "round_even": ROUND_HALF_EVEN, "floor": ROUND_FLOOR, "ceil": ROUND_CEILING}[name]
        return (x / step).to_integral_value(mode) * step

    def pick(self, value, table):
        wanted = self.value(value)
        for k, v in zip(table.keys, table.values):
            key = self.value(k)
            if key == wanted or (isinstance(key, str) and isinstance(wanted, str) and key.casefold() == wanted.strip().casefold()):
                return self.number(v)
        raise TaxError(f"no value for {wanted!s} in {ast.get_source_segment(self.source, table)}")

    def scale(self, name, value, table):
        """brackets: each slice at its own rate. whole: the entire amount at the rate of the bracket it reaches."""
        x, total, low, open_end = self.number(value), Decimal(0), Decimal(0), False
        for k, v in zip(table.keys, table.values):
            if open_end:
                raise TaxError("'above' must be the last bracket")
            open_end = isinstance(k, ast.Name) and k.id.lower() == "above"
            high, rate = None if open_end else self.number(k), self.number(v)
            if high is not None and high <= low and not (high == 0 and low == 0):
                raise TaxError("brackets are given by their upper limit, in increasing order")
            if abs(rate) > 1:
                raise TaxError(f"rate {rate} is over 100%: write 20% or 0.20")
            if x <= 0:
                continue
            if name == "whole" and (high is None or x <= high):
                self.slices.append((x, rate))
                return x * rate
            if x > low:
                part = (x if high is None else min(x, high)) - low
                self.slices.append((part, rate))
                total += part * rate
            low = low if high is None else high
        if x > low and not open_end:
            raise TaxError(f"{x} is over the last bracket: add 'above: rate', or 'above: 0%' if nothing is due")
        return total if name == "brackets" else Decimal(0)


def compute(rules, given, places, details=None):
    """Returns {name: value} of every step. Given values replace the constants of the rules that have the same name."""
    values = dict(given)
    sheet = Sheet(values, places)
    with localcontext(Context(prec=40)):
        for name, tree, formula, source, _ in rules:
            if name in given:
                if not re.fullmatch(r"-?[\d_.]+\s*%?", source):
                    raise TaxError(f"{name} is both given and computed by a rule: keep only one.")
                continue
            sheet.source, sheet.slices = formula, []
            try:
                values[name] = sheet.value(tree)
            except TaxError as e:
                raise TaxError(f"{name} = {source}: {e}.") from None
            except (DecimalException, OverflowError, RecursionError):
                raise TaxError(f"{name} = {source}: this cannot be computed.") from None
            if isinstance(values[name], bool):
                raise TaxError(f"{name} = {source}: a number is expected. Use: 100 if condition else 0.")
            if details is not None and sheet.slices:
                details[name] = " + ".join(f"{shown('', part, places)} at {shown('rate', rate * 100, places):f}% = {shown('', part * rate, places)}"
                                           for part, rate in sheet.slices if rate)
    return values


def shown(name, v, places, plain=False):
    """Money in the decimals of its currency; rates and plain numbers as they are."""
    if not isinstance(v, Decimal):
        return v
    if plain or RATE.search(name):
        v = round(v, 6)
        return v.quantize(Decimal(1)) if v == v.to_integral_value() else v.normalize()
    return v.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def values_of(values):
    out = {}
    for k, v in (values or {}).items():
        name = slug(k)
        if isinstance(v, bool) or v is None:
            raise TaxError(f"{k} must be a number.")
        if isinstance(v, (int, float)):
            out[name] = Decimal(str(v))
            continue
        text = str(v).strip()
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(%?)", text)
        if m:
            out[name] = Decimal(m[1]) / (100 if m[2] else 1)
        elif re.search(r"\d", text) and not re.search(r"[A-Za-z]{2}", text):
            raise TaxError(f"{k}: write the number simply, 1234.56, not {text!r}.")
        else:
            out[name] = text  # a word: a category, a currency…
        if isinstance(out[name], Decimal) and not out[name].is_finite():
            raise TaxError(f"{k} must be a number.")
    return out


def decimals(currency):
    code = str(currency or "").strip().upper()
    if code and not re.fullmatch(r"[A-Z]{3}", code):
        raise TaxError("currency is a three-letter code: USD, EUR, JPY…")
    return code, DECIMALS.get(code, 2)


def run(rules, values=None, currency="", path=None, sheet=""):
    """Returns ([(title, names, rows)], notes)."""
    code, places = decimals(currency)
    rules, given = parse(rules), values_of(values)
    notes = []
    if path is None:
        details = {}
        result = compute(rules, given, places, details)
        source = {name: (s, c) for name, _, _, s, c in rules}
        rows = [(n, shown(n, v, places, n in given or re.fullmatch(r"-?[\d_.]+\s*%?", source.get(n, ("",))[0])),
                 "given" if n in given else source[n][0] + (f"  # {source[n][1]}" if source[n][1] else "")) for n, v in result.items()]
        return [("Computed in " + code if code else "Computed", ["step", code or "value", "rule"], rows)], [f"{n}: {d}" for n, d in details.items() if d]
    import duckdb
    con = duckdb.connect()
    try:
        _, warnings = data.load(con, path, "data", sheet)
        cursor = con.execute("SELECT * FROM data")
        names, lines = [c[0] for c in cursor.description], cursor.fetchall()
    finally:
        con.close()
    totals = {int(n) for w in warnings if "look like totals" in w for n in re.findall(r"\d+", w.rsplit("NOT IN", 1)[-1])}
    if totals:
        lines = [r for r in lines if r[0] not in totals]
        notes.append(f"line(s) {', '.join(map(str, sorted(totals)))} look like totals: left out of the calculation.")
    notes += [f"WARNING {w}" for w in warnings if "look like totals" not in w]
    if clash := [n for n in given if n in names]:
        raise TaxError(f"{', '.join(clash)}: both a column of the file and a given value.")
    if clash := [r[0] for r in rules if r[0] in names]:
        raise TaxError(f"{', '.join(clash)}: already a column of the file. Give the step another name.")
    varying = [r[0] for r in rules if not re.fullmatch(r"-?[\d_.]+\s*%?", r[3])]
    out = []
    for r in lines:
        row = {n: Decimal(v) if isinstance(v, int) and not isinstance(v, bool) else v for n, v in zip(names, r)}
        try:
            result = compute(rules, {**given, **row}, places)
        except TaxError as e:
            raise TaxError(f"Line {r[0]} of {path.name}: {e} Columns: {', '.join(names[1:])}.") from None
        out.append([*r[1:], *(shown(n, result[n], places) for n in varying)])
    # Totals of what is printed, so that the columns add up.
    def column(i, name):
        cells = [r[i] for r in out if r[i] is not None]
        return sum(cells, Decimal(0)) if cells and all(isinstance(c, Decimal) for c in cells) and not RATE.search(name) else ""
    total = ["TOTAL", *(column(i, n) for i, n in enumerate(names[2:], 1))]
    total += ["" if RATE.search(n) else sum((r[len(names) - 1 + i] for r in out), Decimal(0)) for i, n in enumerate(varying)]
    tables = [(f"{path.name}, {len(out)} lines" + (f", in {code}" if code else ""), [*names[1:], *varying], [*out, total])]
    tables.append(("Rules applied to each line", ["name", "formula", "note"],
                   [(n, str(v), "given") for n, v in given.items()] + [(n, s, c) for n, _, _, s, c in rules if n not in given]))
    return tables, notes


# ---------- Saved regimes ----------

def save(folder, name, rules, currency):
    """One readable text file per regime, that the user can edit."""
    parse(rules)
    code, _ = decimals(currency)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    text = rules if isinstance(rules, str) else "\n".join(map(str, rules))
    lines = [x.strip() for x in re.split(r"[\n;]", text) if x.strip()]
    target = folder / f"{slug(name)}.txt"
    target.write_text("\n".join([f"# {name}, saved on {datetime.date.today()}", f"# currency: {code}", *lines]) + "\n", encoding="utf-8")
    return target


def saved(folder):
    return sorted(p.stem for p in folder.glob("*.txt")) if folder.is_dir() else []


def load(folder, name):
    file = folder / f"{slug(name)}.txt"
    if not file.is_file():
        raise TaxError(f"No saved regime named {name!r}. Saved: {', '.join(saved(folder)) or 'none'}. Ask the user for the rates and limits, with their year.")
    text = file.read_text(encoding="utf-8")
    m = re.search(r"^# currency: ([A-Z]{3})", text, re.M)
    return text, m[1] if m else "", text.splitlines()[0].lstrip("# ")
