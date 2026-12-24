"""Accounting and finance operations. Everything is computed here, the same way each time: the model only picks one.

Ledger operations read the French standard file (FEC) or any journal with accounts, debits and credits, and use the
French chart of accounts (PCG). They return tables: [(title, column names, rows)] and a list of notes.
"""
import datetime
import itertools
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import data

ZERO, CENT = Decimal("0.00"), Decimal("0.01")
FEC = ["journalcode", "journallib", "ecriturenum", "ecrituredate", "comptenum", "comptelib", "compauxnum", "compauxlib",
       "pieceref", "piecedate", "ecriturelib", "debit", "credit", "ecriturelet", "datelet", "validdate", "montantdevise", "idevise"]
# Accepted column names, best first. "=": this exact name only.
NAMES = {
    "journal": "journalcode journal code_journal jnl",
    "num": "ecriturenum n_ecriture num_ecriture numero_ecriture no_ecriture entry_number entry_no entry mouvement =num =numero =no =n",
    "date": "ecrituredate date_ecriture date_comptable date_operation date_op date_facture invoice_date entry_date date",
    "account": "comptenum n_compte num_compte numero_compte no_compte account_number account_no account compte",
    "account_name": "comptelib intitule_compte libelle_compte account_name intitule",
    "aux": "compauxnum compteauxnum auxiliaire compte_auxiliaire code_tiers",
    "aux_name": "compauxlib compteauxlib tiers client customer fournisseur supplier nom name",
    "ref": "pieceref n_piece num_piece numero_piece piece n_facture num_facture numero_facture invoice_number invoice_no invoice "
           "facture reference ref",
    "ref_date": "piecedate date_piece",
    "label": "ecriturelib libelle_ecriture libelle label description designation communication",
    "debit": "debit debits montant_debit",
    "credit": "credit credits montant_credit",
    "amount": "montant_ttc total_ttc ttc montant amount total montant_eur amount_eur value valeur",
    "side": "sens side",
    "letter": "ecriturelet lettrage lettre letter",
    "valid": "validdate date_validation",
}
DATES, AMOUNTS = ("date", "ref_date", "valid"), ("debit", "credit", "amount")
# Default late payment rates between businesses in France: ECB rate of January 1 or July 1, plus 10 points.
# Source: entreprendre.service-public.gouv.fr/vosdroits/F23211. Add a line every six months.
LATE_RATES = {(2026, 1): Decimal("12.15"), (2026, 2): Decimal("12.40")}
lang = "en"


def t(english, french):
    return french if lang == "fr" else english


def cents(v):
    return v.quantize(CENT, ROUND_HALF_UP)


def number(v, name):
    try:
        out = Decimal(str(v).replace(" ", "").replace(" ", "").replace(",", "."))
    except InvalidOperation:
        out = None
    if out is None or not out.is_finite():
        raise data.DataError(f"{name} must be a number, not {v!r}.")
    return out


def to_date(v):
    if isinstance(v, datetime.date):
        return v
    text = str(int(v) if isinstance(v, Decimal) and v == v.to_integral_value() else v or "").strip()
    if m := re.fullmatch(r"(\d{4})(\d\d)(\d\d)", text):
        text = "-".join(m.groups())
    return data.to_date(text)


def ask_date(v, name):
    if v in (None, ""):
        return None
    d = to_date(v)
    if not d:
        raise data.DataError(f"{name} must be a date such as 2026-12-31, not {v!r}.")
    return d


# ---------- Reading ----------

class Line:
    """One line of a journal, or one movement of any other table."""
    __slots__ = (*NAMES, "line", "value")

    def __init__(self, **values):
        for k in self.__slots__:
            setattr(self, k, values.get(k, ZERO if k in AMOUNTS else ""))


class Table(list):
    notes, columns, found = (), (), {}


def read(path, sheet=""):
    """Lines of a file, with its columns recognized by their names."""
    if path.stat().st_size > 300_000_000:
        raise data.DataError("File too large (over 300 MB).")
    rows, notes = data.read_excel(path, sheet) if path.suffix.lower() in data.EXCEL else data.read_csv(path)
    head = data.find_header(rows) if rows else None
    if head is None:
        raise data.DataError(f"{path.name}: no header line found.")
    used = set()
    columns = [data.identifier(c, used) if c != "" else "" for c in rows[head]]
    found = {}
    for key, names in NAMES.items():
        for name in names.split():
            i = next((i for i, c in enumerate(columns) if (c == name.strip("=") or c.startswith(name + "_")) and i not in found.values()), None)
            if i is not None:
                found[key] = i
                break
    if "account" not in found and "ref" not in found and "num" in found:  # a list of invoices
        found["ref"] = found.pop("num")
    body = [(n, r) for n, r in enumerate(rows[head + 1:], head + 2) if any(c != "" for c in r)]
    money = [found[k] for k in AMOUNTS if k in found]
    texts = {r[i] for _, r in body for i in money if i < len(r) and isinstance(r[i], str) and r[i]}
    parsed = {x: data.strip_number(x)[0] for x in texts}
    mark, _ = data.decimal_mark([p for p in parsed.values() if p])
    out, bad, totals = Table(), [], []
    for n, r in body:
        if any(isinstance(c, str) and data.TOTAL_WORDS.match(c) for c in r) and not ("account" in found and r[found["account"]] != ""):
            totals.append(n)
            continue
        x = Line(line=n)
        for key, i in found.items():
            v = r[i] if i < len(r) else ""
            if key in AMOUNTS:
                if isinstance(v, str):
                    value = data.to_decimal(parsed[v], mark) if parsed.get(v) else None
                    if value is None and v:
                        bad.append(f"line {n}: '{v[:30]}'")
                    v = value or ZERO
                v = cents(v)
            elif key in DATES:
                d = to_date(v)
                if v != "" and d is None:
                    bad.append(f"line {n}: date '{str(v)[:30]}'")
                v = d
            else:
                v = str(int(v) if isinstance(v, Decimal) and v == v.to_integral_value() else v)  # 512000, not 5.12E+5
            setattr(x, key, v)
        if "side" in found and "debit" not in found:
            credit = x.side.strip().upper() in ("C", "-1", "CREDIT", "CR")
            x.debit, x.credit = (ZERO, x.amount) if credit else (x.amount, ZERO)
        out.append(x)
    if bad:
        notes.append(f"WARNING {path.name}: {len(bad)} unreadable value(s) IGNORED ({', '.join(bad[:5])})")
    if totals:
        notes.append(f"{path.name}: total line(s) {', '.join(map(str, totals[:5]))} left out")
    out.notes, out.columns, out.found = notes, columns, found
    return out


def ledger(path, sheet=""):
    lines = read(path, sheet)
    missing = [k for k in ("date", "account") if k not in lines.found]
    if not {"debit", "credit"} <= lines.found.keys() and not {"amount", "side"} <= lines.found.keys():
        missing.append("debit and credit")
    if missing:
        raise data.DataError(f"{path.name} is not a journal: no column for {', '.join(missing)}. Columns: "
                             f"{', '.join(c for c in lines.columns if c)}. For another kind of table, use Data with sql.")
    if not any(x.date and x.account for x in lines):
        raise data.DataError(f"{path.name}: no entry found.")
    return lines


def period(lines, start, end):
    return [x for x in lines if x.date and (not start or x.date >= start) and (not end or x.date <= end)]


def is_opening(x):
    return x.journal.upper() in ("AN", "ANO", "RAN", "ANC", "A NOUVEAUX", "A NOUVEAU", "OUV") or bool(
        re.match(r"(a|à)[ -]nouveau|report a nouveau|solde d.ouverture|opening balance", x.label, re.I))


def entry_keys(lines):
    """Entries are numbered for the whole file, or separately in each journal."""
    journals = defaultdict(set)
    for x in lines:
        journals[x.num].add(x.journal)
    per_journal = sum(len(j) > 1 for j in journals.values()) > 0.2 * len(journals)
    return per_journal, (lambda x: (x.journal, x.num)) if per_journal else (lambda x: ("", x.num))


def who(x):
    return x.aux_name or x.aux or x.account


# ---------- Ledger operations ----------

details = None  # every problem of the last audit, when only a part was shown


def audit(lines, start=None, end=None):
    """Looks for the classic mistakes of a journal."""
    global details
    failed, passed = [], []

    def check(title, problems):
        if problems:
            failed.append((title, problems))
        else:
            passed.append(title)
    if "journalcode" in lines.columns:
        columns = [c.replace("compteaux", "compaux") for c in lines.columns]
        check(t("Columns of the FEC standard", "Colonnes du FEC"),
              [(t("header", "en-tête"), t(f"missing column {c}", f"colonne absente : {c}")) for c in FEC if c not in columns])
    debit, credit = sum((x.debit for x in lines), ZERO), sum((x.credit for x in lines), ZERO)
    check(t("Total debit = total credit", "Total débit = total crédit"),
          [] if debit == credit else [(t("whole file", "tout le fichier"), t(f"difference of {debit - credit}", f"écart de {debit - credit}"))])
    per_journal, key = entry_keys(lines)
    entries = defaultdict(list)
    for x in lines:
        entries[key(x)].append(x)

    def name(k):
        first = entries[k][0]
        return " ".join(filter(None, (t("entry", "écriture"), first.num, first.journal, first.ref and f"({first.ref})")))
    if "num" in lines.found:
        check(t("Each entry is balanced", "Chaque écriture est équilibrée"), [
            (name(k), t(f"debit - credit = {d}", f"débit - crédit = {d}")) for k, ls in entries.items()
            if (d := sum((x.debit - x.credit for x in ls), ZERO))])
        gaps = []
        series = defaultdict(set)
        for j, n in entries:
            if m := re.search(r"(\d+)$", n):
                series[j, n[:m.start()]].add(int(m[1]))
        for (j, prefix), numbers in series.items():
            holes = sorted(set(range(min(numbers), max(numbers) + 1)) - numbers) if max(numbers) - min(numbers) < 10 ** 6 else []
            gaps += [(f"{j} {prefix}{n}".strip(), t("missing entry number", "numéro d'écriture manquant")) for n in holes]
        check(t("No gap in the entry numbers", "Numérotation sans rupture"), gaps)
        twins = defaultdict(list)
        for k, ls in entries.items():
            twins[tuple(sorted((x.date or datetime.date.min, x.ref, x.account, x.aux, x.debit, x.credit) for x in ls))].append(k)
        check(t("No entry recorded twice", "Aucune écriture en double"), [
            (name(ks[1]), t(f"identical to {name(ks[0])}", f"identique à : {name(ks[0])}")) for ks in twins.values() if len(ks) > 1])
    dates = [x.date for x in lines if x.date]
    if dates and not (start and end):
        year = max({d.year for d in dates}, key=[d.year for d in dates].count)
        span = max(dates) - min(dates)
        if span.days > 366 or min(dates).year != max(dates).year:
            # A shifted financial year: 12 months that hold nearly everything.
            start, end = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
            if sum(start <= d <= end for d in dates) < 0.9 * len(dates):
                start = end = None
    if start and end:
        check(t(f"Dates between {start} and {end}", f"Dates entre le {start:%d/%m/%Y} et le {end:%d/%m/%Y}"),
              [(name(key(x)), t(f"line {x.line}, date {x.date}", f"ligne {x.line}, date {x.date:%d/%m/%Y}"))
               for x in lines if x.date and not start <= x.date <= end])
    # One check per kind of mistake: thousands of harmless empty lines must not hide a rare serious one.
    for title, why, wrong in (
            (t("A date on each line", "Une date sur chaque ligne"), t("no date", "pas de date"), lambda x: not x.date),
            (t("An account on each line", "Un compte sur chaque ligne"), t("no account", "pas de compte"), lambda x: not x.account),
            (t("Debit or credit, not both", "Débit ou crédit, pas les deux"), t("both debit and credit", "débit et crédit à la fois"), lambda x: x.debit and x.credit),
            (t("No negative amount", "Aucun montant négatif"), t("negative amount", "montant négatif"), lambda x: x.debit < 0 or x.credit < 0)):
        check(title, [(t(f"line {x.line}", f"ligne {x.line}"), why) for x in lines if wrong(x)])
    check(t("Accounts of the French chart", "Comptes du plan comptable"), sorted({
        (t("account", "compte") + " " + x.account, t("unknown class", "classe inconnue")) for x in lines
        if x.account and not re.match(r"[1-8]\d", x.account)}))
    if "ref" in lines.found:
        check(t("A supporting document on each line", "Une pièce justificative sur chaque ligne"), [
            (t(f"line {x.line}", f"ligne {x.line}"), x.label) for x in lines if not x.ref])
        bills = defaultdict(set)
        for x in lines:
            if x.account.startswith("401") and x.credit and x.ref:
                bills[who(x), x.ref, x.credit].add((x.date, key(x)))
        check(t("No supplier invoice recorded on two dates", "Aucune facture fournisseur saisie à deux dates"), [
            (f"{w} {ref}", t(f"{v} recorded {len(s)} times", f"{v} saisie {len(s)} fois"))
            for (w, ref, v), s in bills.items() if len({d for d, _ in s}) > 1])
    balances = defaultdict(lambda: ZERO)
    for x in sorted(lines, key=lambda x: x.date or datetime.date.min):
        balances[x.account] += x.debit - x.credit
    check(t("Suspense and transfer accounts are cleared", "Comptes d'attente et de virement soldés"), [
        (t("account", "compte") + " " + a, t(f"balance {v}", f"solde {v}")) for a, v in sorted(balances.items())
        if a.startswith(("471", "472", "473", "58")) and v])
    cash, low = defaultdict(lambda: ZERO), {}
    days = defaultdict(lambda: ZERO)
    for x in lines:
        if x.account.startswith("53") and x.date:
            days[x.account, x.date] += x.debit - x.credit
    for (a, d), v in sorted(days.items()):
        cash[a] += v
        if cash[a] < 0:
            low.setdefault(a, (d, cash[a]))
    check(t("Cash is never negative", "Caisse jamais négative"), [
        (t("account", "compte") + " " + a, f"{v} ({d})") for a, (d, v) in low.items()])
    check(t("An amount on each line", "Un montant sur chaque ligne"), [
        (t(f"line {x.line}", f"ligne {x.line}"), t("no amount", "pas de montant")) for x in lines if not x.debit and not x.credit])
    # On the screen, every kind of problem is shown; the Excel file has them all.
    found = sum(len(ps) for _, ps in failed)
    shown, out = 25 if found <= 60 else max(3, 60 // len(failed) - 1), []
    for title, problems in failed:
        out += [(title, where, detail) for where, detail in problems[:shown]]
        if len(problems) > shown:
            out.append((title, "…", t(f"{len(problems) - shown} more", f"{len(problems) - shown} de plus")))
    details = [(title, where, detail) for title, problems in failed for where, detail in problems] if len(out) < found else None
    notes = [t("Checks passed: ", "Contrôles réussis : ") + "; ".join(passed)] if passed else []
    notes.append(t("This does not replace the official test tool of the tax administration, nor an accountant.",
                   "Ceci ne remplace ni l'outil de test officiel de l'administration, ni un expert-comptable."))
    if per_journal:
        notes.append(t("Entries are numbered separately in each journal.", "Les écritures sont numérotées par journal."))
    summary = [(t("Lines", "Lignes"), len(lines)), (t("Entries", "Écritures"), len(entries)), (t("Total debit", "Total débit"), debit),
               (t("Total credit", "Total crédit"), credit), (t("Problems found", "Anomalies trouvées"), found)]
    return [(t("Summary", "Résumé"), [t("Item", "Élément"), t("Value", "Valeur")], summary),
            (t("Problems", "Anomalies"), [t("Check", "Contrôle"), t("Where", "Où"), t("Detail", "Détail")], out)], notes


def trial_balance(lines, start=None, end=None, account=""):
    totals = defaultdict(lambda: [ZERO, ZERO])
    names = {}
    for x in period(lines, start, end):
        if x.account.startswith(account):
            totals[x.account][0] += x.debit
            totals[x.account][1] += x.credit
            names.setdefault(x.account, x.account_name)
    rows = [(a, names[a], d, c, max(d - c, ZERO), max(c - d, ZERO)) for a, (d, c) in sorted(totals.items())]
    if not rows:
        raise data.DataError("No entry for this account and period.")
    rows.append(("TOTAL", "", *(sum((r[i] for r in rows), ZERO) for i in range(2, 6))))
    balance = rows[-1][4] - rows[-1][5]
    return [(t("Trial balance", "Balance générale"), [t("Account", "Compte"), t("Name", "Intitulé"), t("Debit", "Débit"), t("Credit", "Crédit"),
            t("Debit balance", "Solde débiteur"), t("Credit balance", "Solde créditeur")], rows)], (
        [t(f"Balance of accounts {account}*: {abs(balance)} {'debit' if balance >= 0 else 'credit'}",
           f"Solde des comptes {account}* : {abs(balance)} {'débiteur' if balance >= 0 else 'créditeur'}")] if account else [])


def account_ledger(lines, start=None, end=None, account=""):
    if not account:
        raise data.DataError("Give the account, for example 512 or 411000.")
    chosen = sorted((x for x in lines if x.account.startswith(account) and x.date), key=lambda x: (x.date, x.line))
    balance = sum((x.debit - x.credit for x in chosen if start and x.date < start), ZERO)
    rows = [(start, "", t("Opening balance", "Solde initial"), None, None, balance)] if start else []
    for x in chosen:
        if (not start or x.date >= start) and (not end or x.date <= end):
            balance += x.debit - x.credit
            rows.append((x.date, x.ref, x.label, x.debit, x.credit, balance))
    if not rows:
        raise data.DataError("No entry for this account and period.")
    return [(t(f"Account {account}", f"Compte {account}"), [t("Date", "Date"), t("Document", "Pièce"), t("Label", "Libellé"), t("Debit", "Débit"),
            t("Credit", "Crédit"), t("Balance", "Solde")], rows)], [
        t(f"Final balance: {abs(balance)} {'debit' if balance >= 0 else 'credit'}",
          f"Solde final : {abs(balance)} {'débiteur' if balance >= 0 else 'créditeur'}")]


def balances(lines, start, end):
    """Function that sums the balances (debit - credit) of accounts by prefix, with exceptions."""
    totals = defaultdict(lambda: ZERO)
    for x in period(lines, start, end):
        totals[x.account] += x.debit - x.credit

    def total(*prefixes, but=()):
        return sum((v for a, v in totals.items() if a.startswith(prefixes) and not (but and a.startswith(tuple(but)))), ZERO)
    return total


def income_statement(lines, start=None, end=None):
    """Intermediate balances (soldes intermédiaires de gestion) down to the net result."""
    total = balances(lines, start, end)
    goods = -total("707", "7097") - total("607", "6037", "6097")
    production = -total("70", but=("707", "7097")) - total("71", "72")
    used = total("60", but=("607", "6037", "6097")) + total("61", "62")
    added = goods + production - used
    gross = added - total("74") - total("63") - total("64")
    other = -total("75", "781", "791") - total("65") - total("681")
    operating = gross + other
    financial = -total("76", "786", "796") - total("66") - total("686")
    current = operating + financial
    special = -total("77", "787", "797") - total("67") - total("687")
    tax = total("69")
    net = -total("7") - total("6")
    rest = net - (current + special - tax)
    rows = [(t("Revenue", "Chiffre d'affaires net"), -total("70")), (t("Trading margin", "Marge commerciale"), goods),
            (t("Production", "Production de l'exercice"), production),
            (t("Purchases and external services", "Consommations en provenance de tiers"), -used), (t("Value added", "Valeur ajoutée"), added),
            (t("Operating subsidies", "Subventions d'exploitation"), -total("74")), (t("Taxes other than income tax", "Impôts et taxes"), -total("63")),
            (t("Staff costs", "Charges de personnel"), -total("64")), (t("Gross operating surplus (EBE)", "Excédent brut d'exploitation (EBE)"), gross),
            (t("Depreciation, provisions and other", "Dotations, reprises et autres"), other),
            (t("Operating result", "Résultat d'exploitation"), operating), (t("Financial result", "Résultat financier"), financial),
            (t("Result before tax and exceptional items", "Résultat courant avant impôts"), current),
            (t("Exceptional result", "Résultat exceptionnel"), special), (t("Profit sharing and income tax", "Participation et impôt sur les bénéfices"), -tax)]
    if rest:
        rows.append((t("Not classified", "Non classé"), rest))
    rows.append((t("NET RESULT", "RÉSULTAT NET"), net))
    notes = []
    if not tax and net > 0:
        notes.append(t("No income tax (account 69) is recorded: the net result is before income tax.",
                       "Aucun impôt sur les bénéfices (compte 69) n'est comptabilisé : le résultat net est avant impôt."))
    if rest:
        notes.append(t("WARNING some accounts of classes 6 and 7 fit no line.", "WARNING certains comptes de classe 6 ou 7 n'entrent dans aucune ligne."))
    notes.append(t("Layout: usual French intermediate balances; check exceptional items against the 2025 chart of accounts.",
                   "Présentation : soldes intermédiaires de gestion usuels ; vérifier l'exceptionnel selon le plan comptable 2025."))
    return [(t("Income statement", "Compte de résultat"), [t("Line", "Ligne"), t("Amount", "Montant")], rows)], notes


def balance_sheet(lines, start=None, end=None):
    """Simplified balance sheet: each third party goes on the side of its balance, without offsetting."""
    totals = defaultdict(lambda: ZERO)
    for x in period(lines, None, end):
        totals[x.account, who(x) if x.account.startswith(("40", "41")) else ""] += x.debit - x.credit

    def side(prefixes, sign):
        return sum((sign * v for (a, _), v in totals.items() if a.startswith(prefixes) and sign * v > 0), ZERO)

    def net(*prefixes):
        return sum((v for (a, _), v in totals.items() if a.startswith(prefixes)), ZERO)
    result = -net("6") - net("7")
    others = ("42", "43", "44", "45", "46", "47", "48")
    assets = [(t("Fixed assets, net", "Immobilisations nettes"), net("2")), (t("Inventory, net", "Stocks nets"), net("3")),
              (t("Customers", "Créances clients"), side(("41",), 1) + net("491")),
              (t("Other receivables (including VAT)", "Autres créances (dont TVA)"), side(("40", *others), 1) + net("495", "496")),
              (t("Cash and bank", "Trésorerie"), side(("5",), 1))]
    debts = [(t("Equity before the result", "Capitaux propres hors résultat"), -net("10", "11", "12", "13", "14")),
             (t("Result of the year", "Résultat de l'exercice"), result), (t("Provisions", "Provisions"), -net("15")),
             (t("Loans", "Emprunts et dettes financières"), -net("16", "17", "18")), (t("Suppliers", "Dettes fournisseurs"), side(("40",), -1)),
             (t("Taxes and social charges", "Dettes fiscales et sociales"), side(("42", "43", "44"), -1)),
             (t("Other debts", "Autres dettes"), side(("41", "45", "46", "47", "48"), -1)), (t("Overdrafts", "Découverts bancaires"), side(("5",), -1))]
    left, right = sum(v for _, v in assets), sum(v for _, v in debts)
    notes = [t("Simplified: VAT to recover and VAT to pay are not offset.", "Simplifié : TVA déductible et TVA collectée ne sont pas compensées.")]
    if left != right:
        notes.append(t(f"WARNING assets and liabilities differ by {left - right}: run the audit.",
                       f"WARNING actif et passif diffèrent de {left - right} : lancer le contrôle (audit)."))
    if not any(is_opening(x) for x in lines):
        notes.append(t("WARNING no opening balances in this file: the balance sheet only shows the movements of the year.",
                       "WARNING pas d'à-nouveaux dans ce fichier : le bilan ne montre que les mouvements de l'exercice."))
    head = [t("Line", "Ligne"), t("Amount", "Montant")]
    return [(t("Assets", "Actif"), head, [*assets, (t("TOTAL ASSETS", "TOTAL ACTIF"), left)]),
            (t("Equity and liabilities", "Passif"), head, [*debts, (t("TOTAL EQUITY AND LIABILITIES", "TOTAL PASSIF"), right)])], notes


def monthly(lines, start=None, end=None):
    months = defaultdict(lambda: [ZERO, ZERO, ZERO])
    for x in period(lines, start, end):
        if x.account[:1] in ("6", "7"):
            m, v = months[f"{x.date:%Y-%m}"], x.credit - x.debit
            m[0] += v if x.account.startswith("70") else 0
            m[1] += v if x.account[0] == "7" else 0
            m[2] -= v if x.account[0] == "6" else 0
    if not months:
        raise data.DataError("No income or expense account (classes 6 and 7) for this period.")
    rows = [(m, a, b, c, b - c) for m, (a, b, c) in sorted(months.items())]
    rows.append(("TOTAL", *(sum((r[i] for r in rows), ZERO) for i in range(1, 5))))
    return [(t("Result by month", "Résultat par mois"), [t("Month", "Mois"), t("Revenue", "Chiffre d'affaires"), t("All income", "Total produits"),
            t("All costs", "Total charges"), t("Result", "Résultat")], rows)], [
        t("Yearly entries (depreciation, inventory) weigh on the month they are dated.", "Les écritures annuelles (amortissements, stocks) pèsent sur le mois de leur date.")]


def ratios(lines, start=None, end=None):
    """Working capital, payment times and margins, from the balance sheet and the income statement."""
    (assets, liabilities), notes = balance_sheet(lines, start, end)
    a, d = [v for _, v in assets[2]], [v for _, v in liabilities[2]]
    (income,), _ = income_statement(lines, start, end)
    sales, gross = income[2][0][1], income[2][8][1]
    result, equity = d[1], d[0] + d[1]
    total = balances(lines, start, end)
    vat_out, vat_in = -total("4457"), total("44566")
    bought = total("60", but=("603", "609")) + total("61", "62")
    permanent = equity + d[2] + d[3] - a[0]
    need = a[1] + a[2] + a[3] - d[4] - d[5] - d[6]

    def share(x, y):
        return round(100 * x / y, 1) if y > 0 else None
    rows = [(t("Working capital", "Fonds de roulement"), permanent), (t("Working capital need", "Besoin en fonds de roulement (BFR)"), need),
            (t("Net cash", "Trésorerie nette"), permanent - need), (t("EBE / revenue, %", "Taux d'EBE, en % du CA"), share(gross, sales)),
            (t("Net result / revenue, %", "Taux de résultat net, en % du CA"), share(result, sales)),
            (t("Equity / total liabilities, %", "Autonomie financière, en %"), share(equity, d[-1])),
            (t("Loans / equity, %", "Endettement (emprunts / capitaux propres), en %"), share(d[3], equity)),
            (t("Customer payment time, days", "Délai de paiement clients, en jours"), round(a[2] / (sales + vat_out) * 360, 1) if sales > 0 else None),
            (t("Supplier payment time, days", "Délai de paiement fournisseurs, en jours"), round(d[4] / (bought + vat_in) * 360, 1) if bought > 0 else None)]
    return [(t("Ratios", "Ratios"), [t("Ratio", "Ratio"), t("Value", "Valeur")], rows)], [
        *(n for n in notes if n.startswith("WARNING")), t("Payment times: balances including VAT, compared with a full year of 360 days. They are wrong on a partial "
        "year, or if VAT declarations have emptied the VAT accounts.", "Délais : soldes TTC rapportés à une année complète de 360 jours. Faux sur une année partielle, ou si les "
        "déclarations ont soldé les comptes de TVA.")]


def statements(lines, start=None, end=None):
    """The whole year in one workbook."""
    tables, notes = [], []
    for make in (income_statement, balance_sheet, ratios, monthly, trial_balance):
        more, said = make(lines, start, end)
        tables += more
        notes += [n for n in said if n not in notes]
    return tables, notes


def vat(lines, start=None, end=None):
    """VAT by month from accounts 4457 (collected), 4452 (reverse charge) and 4456 (deductible)."""
    _, key = entry_keys(lines)
    settled = {key(x) for x in lines if x.account.startswith(("4455", "44567"))}
    months = defaultdict(lambda: [ZERO, ZERO])
    for x in period(lines, start, end):
        if key(x) not in settled and not is_opening(x):
            if x.account.startswith(("4457", "4452")):
                months[f"{x.date:%Y-%m}"][0] += x.credit - x.debit
            elif x.account.startswith("4456"):
                months[f"{x.date:%Y-%m}"][1] += x.debit - x.credit
    if not months:
        raise data.DataError("No VAT account (4452, 4456, 4457) for this period.")
    rows = [(m, a, b, a - b) for m, (a, b) in sorted(months.items())]
    if len(rows) > 1:
        rows.append(("TOTAL", *(sum((r[i] for r in rows), ZERO) for i in (1, 2, 3))))
    return [(t("VAT by month", "TVA par mois"), [t("Month", "Mois"), t("Collected", "TVA collectée"), t("Deductible", "TVA déductible"),
            t("To pay (or credit if negative)", "TVA à payer (crédit si négatif)")], rows)], [
        t("Taken from the entries by entry date; declaration entries are left out. For services taxed on receipts, check the date on which VAT is due.",
          "D'après la date des écritures, hors écritures de déclaration. Pour des prestations imposées à l'encaissement, vérifier l'exigibilité.")]


def aged(lines, end=None, side="customers"):
    """Unpaid invoices by age: lettered lines, then same reference, then oldest first."""
    prefix, sign = ("401", -1) if side == "suppliers" else ("411", 1)
    end = end or max(x.date for x in lines if x.date)
    people, oldest_first = defaultdict(list), set()
    for x in lines:
        if x.account.startswith(prefix) and x.date and x.date <= end:
            people[who(x)].append(x)
    rows, credit = [], []
    for name, ls in sorted(people.items()):
        groups = defaultdict(lambda: ZERO)
        for x in ls:
            if x.letter:
                groups[x.letter] += x.debit - x.credit
        ls = [x for x in ls if not x.letter or groups[x.letter]]
        bills = sorted(([x, sign * (x.debit - x.credit)] for x in ls if sign * (x.debit - x.credit) > 0), key=lambda b: b[0].date)
        payments = [[x, -sign * (x.debit - x.credit)] for x in ls if sign * (x.debit - x.credit) < 0]
        for same in (True, False):
            for p in payments:
                for b in bills:
                    if p[1] > 0 and b[1] > 0 and (not same or (p[0].ref and p[0].ref == b[0].ref)):
                        if not same:
                            oldest_first.add(name)
                        paid = min(p[1], b[1])
                        p[1], b[1] = p[1] - paid, b[1] - paid
        for x, left in bills:
            if left:
                date = x.ref_date or x.date
                rows.append((name, x.ref, date, (end - date).days, left))
        if extra := sum((p[1] for p in payments), ZERO):
            credit.append((name, extra))
    steps = [("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), (t("over 90", "plus de 90"), 91, 10 ** 6)]
    ages = [(label, sum(low <= r[3] <= high or (low == 0 and r[3] < 0) for r in rows),
             sum((r[4] for r in rows if low <= r[3] <= high or (low == 0 and r[3] < 0)), ZERO)) for label, low, high in steps]
    ages.append(("TOTAL", len(rows), sum((r[4] for r in rows), ZERO)))
    notes = [t(f"At {end}. Age counted from the invoice date, not the due date.", f"Au {end:%d/%m/%Y}. Ancienneté comptée depuis la date de facture, pas l'échéance.")]
    if oldest_first:
        notes.append(t(f"Payments without a matching reference were set against the oldest invoices ({', '.join(sorted(oldest_first)[:5])}): check them.",
                       f"Règlements sans référence imputés sur les factures les plus anciennes ({', '.join(sorted(oldest_first)[:5])}) : à vérifier."))
    if credit:
        notes.append(t("Paid too much or in advance: ", "Trop-perçus ou avances : ") + ", ".join(f"{n} {v}" for n, v in credit))
    owed = sorted(((name, len(g), sum((r[4] for r in g), ZERO), max(r[3] for r in g)) for name in {r[0] for r in rows}
                   if (g := [r for r in rows if r[0] == name])), key=lambda r: -r[2])
    return [(t("Unpaid by name", "Impayés par tiers"), [t("Name", "Tiers"), t("Invoices", "Factures"), t("Left to pay", "Reste dû"),
             t("Oldest, days", "Plus ancienne, jours")], owed),
            (t("Unpaid by age (days)", "Impayés par ancienneté (jours)"), [t("Days", "Jours"), t("Invoices", "Factures"), t("Amount", "Montant")], ages),
            (t("Unpaid invoices", "Factures impayées"), [t("Name", "Tiers"), t("Invoice", "Facture"), t("Date", "Date"), t("Days", "Jours"), t("Left to pay", "Reste dû")],
             sorted(rows, key=lambda r: r[2]))], notes


# ---------- Matching two lists ----------

def movements(lines, account=""):
    """Signed movements of a journal account, a bank statement or a list of invoices."""
    out = []
    if "account" in lines.found and {"debit", "credit"} <= lines.found.keys():
        account = account or "512"
        for x in lines:
            if x.account.startswith(account) and not is_opening(x):
                x.value = x.debit - x.credit
                out.append(x)
        if not out:
            raise data.DataError(f"No entry on account {account}.")
        return out, True
    for x in lines:
        if {"debit", "credit"} & lines.found.keys():
            x.value = abs(x.credit) - abs(x.debit)  # on a statement, a credit is money received
        elif "amount" in lines.found:
            x.value = x.amount
        else:
            raise data.DataError("No amount column (amount, or debit and credit).")
        if x.value:
            out.append(x)
    return out, False


def reconcile(first, second, names, account="", days=10):
    """Matches two lists: same amount and reference, then same amount and close date, then one amount for several."""
    (left, booked), (right, _) = movements(first, account), movements(second, account)

    flipped = False
    if not booked:  # a list of purchases is positive, its payments are negative on the statement
        known = {y.value for y in right}
        flipped = sum(-x.value in known for x in left) > sum(x.value in known for x in left)
        for x in left if flipped else ():
            x.value = -x.value

    def flat(x):
        return re.sub(r"[^A-Z0-9]", "", f"{x.ref} {x.label}".upper())

    def cited(a, b):
        ra, rb = (re.sub(r"[^A-Z0-9]", "", x.ref.upper()) for x in (a, b))
        return (len(ra) >= 4 and ra in flat(b)) or (len(rb) >= 4 and rb in flat(a))

    def gap(a, b):
        return abs((a.date - b.date).days) if a.date and b.date else 0
    free, pairs, grouped = defaultdict(list), [], []
    for y in right:
        free[y.value].append(y)
    for close in (lambda a, b: cited(a, b), lambda a, b: gap(a, b) <= days, lambda a, b: not booked and bool(
            a.aux_name) and a.aux_name.upper() in f"{b.label} {b.aux_name}".upper() and gap(a, b) <= 120):
        for x in list(left):
            options = [y for y in free[x.value] if close(x, y)]
            if options:
                y = min(options, key=lambda y: gap(x, y))
                free[x.value].remove(y)
                left.remove(x)
                pairs.append((x, y))
    alone = [y for ys in free.values() for y in ys]

    def families(ls):
        """Lines of one day that belong together (all the salaries, all the invoices of a customer), by their total."""
        sets = defaultdict(list)
        for x in ls:
            name = f"{x.label} {x.aux_name}".upper()
            plain = " ".join(w for w in re.findall(r"\w+", name) if not re.search(r"\d", w))
            stem = re.sub(r"[\W_]*[^\W_]*$", "", x.ref.upper())
            for kind, key in (("name", name), ("words", plain), ("document", stem), ("day", "all")):
                if key:
                    sets[kind, key, x.date, x.value > 0].append(x)
        totals = defaultdict(list)
        for group in sets.values():
            if len(group) > 1:
                totals[sum(x.value for x in group)].append(group)
        return totals
    for some, others, swap in ((alone, left, False), (left, alone, True)):  # one transfer for a whole batch
        totals, used = families(others), set()
        for y in list(some):
            options = [g for g in totals.get(y.value, ()) if gap(g[0], y) <= days and not used & {id(x) for x in g}]
            if options:
                group = min(options, key=lambda g: (gap(g[0], y), len(g)))
                used |= {id(x) for x in group}
                some.remove(y)
                grouped.append((y, group, swap))
        others[:] = [x for x in others if id(x) not in used]
    skipped = len(alone) * len(left) > 4_000_000  # trying every combination would take minutes
    for some, others, swap in ((alone, left, False), (left, alone, True)):  # one payment for several invoices
        for y in () if skipped else list(some):
            near = [x for x in others if gap(x, y) <= max(days, 10 if booked else 60) and x.value * y.value > 0][:18]
            group = next((g for n in (2, 3, 4) for g in itertools.combinations(near, n) if sum(x.value for x in g) == y.value), None)
            if group:
                some.remove(y)
                for x in group:
                    others.remove(x)
                grouped.append((y, group, swap))

    def table(title, ls):
        ls = sorted(ls, key=lambda x: x.date or datetime.date.min)
        rows = [(x.date, x.ref, x.label or x.aux_name, x.value) for x in ls]
        plus, minus = sum((x.value for x in ls if x.value > 0), ZERO), sum((x.value for x in ls if x.value < 0), ZERO)
        if plus and minus:
            rows += [(None, "", t("Subtotal, positive", "Sous-total, positifs"), plus), (None, "", t("Subtotal, negative", "Sous-total, négatifs"), minus)]
        rows.append((None, "", "TOTAL", plus + minus))
        return title, [t("Date", "Date"), t("Document", "Pièce"), t("Label", "Libellé"), t("Amount", "Montant")], rows
    summary = [(t("Matched one to one", "Rapprochés un à un"), len(pairs), sum((x.value for x, _ in pairs), ZERO)),
               (t("Matched in groups (to check)", "Rapprochés par groupes (à vérifier)"), len(grouped), sum((y.value for y, _, _ in grouped), ZERO)),
               (t(f"Only in {names[0]}", f"Seulement dans {names[0]}"), len(left), sum((x.value for x in left), ZERO)),
               (t(f"Only in {names[1]}", f"Seulement dans {names[1]}"), len(alone), sum((x.value for x in alone), ZERO))]
    out = [(t("Reconciliation", "Rapprochement"), [t("Item", "Élément"), t("Lines", "Lignes"), t("Amount", "Montant")], summary),
           table(t(f"Only in {names[0]}", f"Seulement dans {names[0]}"), left), table(t(f"Only in {names[1]}", f"Seulement dans {names[1]}"), alone)]
    if grouped:
        out.append((t("Groups", "Groupes"), [t("Amount", "Montant"), t("Made of", "Composé de")], [
            (y.value, ", ".join(f"{x.ref or x.label} {x.value}" for x in g) if len(g) <= 6 else
             t(f"{len(g)} lines, from", f"{len(g)} lignes, de") + f" {g[0].ref or g[0].label} " + t("to", "à") + f" {g[-1].ref or g[-1].label}") for y, g, _ in grouped]))
    notes = [t(f"Matched by reference, else by amount within {days} days. Positive = money in.",
               f"Rapproché par référence, sinon par montant à {days} jours près. Positif = entrée d'argent.")]
    if skipped:
        notes.append(t("WARNING too many unmatched lines to look for small groups: check that both files cover the same account and the same period.",
                       "WARNING trop de lignes sans correspondance pour chercher de petits groupes : vérifiez que les deux fichiers portent sur le même compte et la même période."))
    if flipped:
        notes.append(t("The first file was read as money going out.", "Le premier fichier a été lu comme des sorties d'argent."))
    if booked and any(is_opening(x) for x in first):
        notes.append(t("Opening balances left out.", "À-nouveaux exclus."))
    return out, notes


# ---------- Finance ----------

def loan(amount, rate, months, insurance=ZERO, start=None):
    """Constant payments; the last one absorbs the rounding."""
    if not 1 <= months <= 600 or amount <= 0 or rate < 0:
        raise data.DataError("A loan needs a positive amount, a rate in % per year and 1 to 600 months.")
    r = rate / 1200
    payment = cents(amount * r / (1 - (1 + r) ** -months)) if r else cents(amount / months)
    monthly = cents(amount * insurance / 1200)
    left, rows = amount, []
    for n in range(1, months + 1):
        interest = cents(left * r)
        paid = left + interest if n == months else min(payment, left + interest)
        left -= paid - interest
        when = add_months(start, n) if start else n
        rows.append((when, paid + monthly, interest, paid - interest, monthly, left))
    cost, insured = sum(x[2] for x in rows), monthly * months
    summary = [(t("Monthly payment without insurance", "Mensualité hors assurance"), payment), (t("Monthly insurance", "Assurance mensuelle"), monthly),
               (t("Total interest", "Coût total des intérêts"), cost), (t("Total insurance", "Coût total de l'assurance"), insured),
               (t("Total paid back", "Total remboursé"), amount + cost + insured), (t("Last payment", "Dernière échéance"), rows[-1][1])]
    return [(t("Loan", "Emprunt"), [t("Item", "Élément"), t("Amount", "Montant")], summary),
            (t("Schedule", "Tableau d'amortissement"), [t("Payment", "Échéance"), t("Paid", "Versement"), t("Interest", "Intérêts"),
             t("Principal", "Capital"), t("Insurance", "Assurance"), t("Left", "Capital restant dû")], rows)], [
        t("Nominal yearly rate divided by 12. Fees and the APR are not included.", "Taux annuel nominal divisé par 12. Frais et TAEG non compris.")]


def add_months(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    last = (datetime.date(y + m // 11, (m + 1) % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(y, m + 1, min(d.day, last))


def depreciation(amount, years, start, method="linear", residual=ZERO, year_end=12):
    """French rules: linear by days on a 360-day year from the date of use; declining by months from the month bought."""
    if years <= 0 or years > 50 or amount <= residual:
        raise data.DataError("Depreciation needs a positive amount and 1 to 50 years.")
    if years != int(years):
        raise data.DataError("Give a whole number of years.")
    if not start:
        raise data.DataError("Give the date of first use (start).")
    years, base = int(years), amount - residual
    closing = start.year + (start.month > year_end)
    rows, left = [], base
    months = (year_end - start.month) % 12  # whole months after this one, until the end of the year
    if method == "declining":
        if years < 3:
            raise data.DataError("The declining method needs at least 3 years.")
        factor = Decimal("1.25") if years <= 4 else Decimal("1.75") if years <= 6 else Decimal("2.25")
        rate = factor / years
        for n in range(years):
            share = cents(left * rate * (months + 1) / 12) if n == 0 else cents(max(left * rate, left / (years - n)))
            share = left if n == years - 1 else min(share, left)
            left -= share
            rows.append((closing + n, share, base - left, left + residual))
        note = t(f"Declining rate {100 * rate:.2f}% (factor {factor}), by months from the month of purchase, then linear when higher. "
                 "Only for eligible new equipment.", f"Taux dégressif {100 * rate:.2f} % (coefficient {factor}), en mois depuis le mois d'acquisition, "
                 "puis linéaire dès qu'il est supérieur. Réservé aux biens neufs éligibles.")
    else:
        days = months * 30 + 30 - min(start.day, 30) + 1
        n = 0
        while left > 0:
            share = cents(base / years * days / 360) if n == 0 else min(cents(base / years), left)
            share = left if n == years or (n == years - 1 and days == 360) else share
            left -= share
            rows.append((closing + n, share, base - left, left + residual))
            n += 1
        note = t("Linear, by days from the date of use, on a 360-day year.", "Linéaire, en jours depuis la mise en service, année de 360 jours.")
    return [(t("Depreciation", "Plan d'amortissement"), [t("Year", "Exercice"), t("Charge", "Dotation"), t("Accumulated", "Cumul"),
            t("Net value", "Valeur nette")], rows)], [note]


def investment(flows, rate):
    if len(flows) < 2 or rate <= -100:
        raise data.DataError("Give the flows, first the investment as a negative amount: [-50000, 12000, 15000].")

    def value(r):
        return sum((f / (1 + r) ** i for i, f in enumerate(flows)), ZERO)
    r = rate / 100
    npv, invested = value(r), -sum((f for f in flows if f < 0), ZERO)
    signs = [f > 0 for f in flows if f]
    changes = sum(a != b for a, b in itertools.pairwise(signs))
    irr = None
    if changes == 1:
        low, high = Decimal("-0.99"), Decimal(10)
        if value(low) * value(high) < 0:
            rising = value(low) < 0
            for _ in range(100):
                middle = (low + high) / 2
                low, high = (middle, high) if (value(middle) < 0) == rising else (low, middle)
            irr = round(low * 100, 2)

    def payback(values):
        total = ZERO
        for i, f in enumerate(values):
            if i and total < 0 <= total + f:
                return round(i - 1 + -total / f, 2)
            total += f
        return None
    discounted = [f / (1 + r) ** i for i, f in enumerate(flows)]
    rows = [(t(f"Net present value at {rate}%", f"VAN à {rate} %"), cents(npv)), (t("Internal rate of return, %", "TRI, en %"), irr),
            (t("Payback, in periods", "Délai de récupération, en périodes"), payback(flows)),
            (t("Discounted payback, in periods", "Délai de récupération actualisé, en périodes"), payback(discounted)),
            (t("Profitability index", "Indice de profitabilité"), round(1 + npv / invested, 3) if invested else None)]
    notes = [t("The first flow is today, the others one period apart.", "Le premier flux est aujourd'hui, les autres espacés d'une période.")]
    if irr is None:
        notes.append(t("No single internal rate of return for these flows.", "Pas de TRI unique pour ces flux."))
    return [(t("Investment", "Investissement"), [t("Item", "Élément"), t("Value", "Valeur")], rows),
            (t("Discounted flows", "Flux actualisés"), [t("Period", "Période"), t("Flow", "Flux"), t("Discounted", "Actualisé")],
             [(i, f, cents(v)) for i, (f, v) in enumerate(zip(flows, discounted, strict=True))])], notes


def late_fee(amount, rate, days, when=None):
    notes = []
    if rate is None:
        when = when or datetime.date.today()
        half = 1 if when.month < 7 else 2
        rate = LATE_RATES.get((when.year, half))
        if rate is None:
            raise data.DataError(f"The official rate of half-year {half} of {when.year} is not known here. Do not guess it: ask the user for "
                                 "the rate written on the invoice, or the current one (ECB rate + 10 points, on service-public.fr).")
        notes.append(t(f"No rate given: official default rate between businesses in France for half-year {half} of {when.year}, {rate}%. The rate "
                       "written on the invoice or the terms of sale comes first. Not for a private customer.",
                       f"Taux non précisé : taux légal par défaut entre professionnels du {half}e semestre {when.year}, {rate} %. Le taux inscrit sur la "
                       "facture ou les conditions de vente est prioritaire. Non applicable à un particulier."))
    if days < 0 or rate < 0:
        raise data.DataError("Days and rate must be positive.")
    fee = cents(amount * rate / 100 * days / 365)
    return [(t("Late payment", "Retard de paiement"), [t("Item", "Élément"), t("Value", "Valeur")], [
        (t("Yearly rate, %", "Taux annuel, en %"), rate), (t("Penalties", "Pénalités de retard"), fee), (t("Fixed recovery fee (between businesses)", "Indemnité forfaitaire (entre professionnels)"), Decimal("40.00")),
        (t("Total to claim", "Total à réclamer"), fee + 40)])], [
        *notes, t("Amount x yearly rate x days / 365. The official rate changes on January 1 and July 1.",
                  "Montant x taux annuel x jours / 365. Le taux officiel change le 1er janvier et le 1er juillet.")]


def break_even(fixed, rate):
    if not 0 <= rate < 100:
        raise data.DataError("rate is the share of variable costs in the revenue, from 0 to 99%.")
    point = cents(fixed / (1 - rate / 100))
    return [(t("Break-even", "Seuil de rentabilité"), [t("Item", "Élément"), t("Value", "Valeur")], [
        (t("Margin on variable costs, %", "Taux de marge sur coûts variables, en %"), 100 - rate), (t("Break-even revenue", "Seuil de rentabilité"), point),
        (t("Per month", "Par mois"), cents(point / 12))])], []


def savings(amount, rate, years, monthly=ZERO):
    """Compound interest once a year, or every month when there are monthly payments."""
    if not 0 < years <= 100:
        raise data.DataError("Give 1 to 100 years.")
    if monthly:
        months, r = int(years * 12), rate / 1200
        final = amount * (1 + r) ** months + (monthly * ((1 + r) ** months - 1) / r if r else monthly * months)
        paid, how = amount + monthly * months, t("Rate / 12 each month, payments at the end of the month.", "Taux / 12 chaque mois, versements en fin de mois.")
    else:
        final, paid = amount * (1 + rate / 100) ** years, amount
        how = t("Interest added once a year.", "Intérêts capitalisés une fois par an.")
    return [(t("Savings", "Placement"), [t("Item", "Élément"), t("Amount", "Montant")], [
        (t("Paid in", "Total versé"), cents(paid)), (t("Interest", "Intérêts"), cents(final) - cents(paid)), (t("Final value", "Valeur finale"), cents(final))])], [how]


LEDGER = {"audit", "trial_balance", "account_ledger", "income_statement", "balance_sheet", "monthly", "ratios", "statements", "vat", "aged_customers", "aged_suppliers"}
OPERATIONS = [*sorted(LEDGER), "reconcile", "loan", "depreciation", "investment", "late_fee", "break_even", "savings"]


def run(operation, paths, sheet="", start="", end="", account="", **v):
    """Returns (tables, notes)."""
    if operation not in OPERATIONS:
        raise data.DataError(f"Unknown operation. Choose: {', '.join(OPERATIONS)}")
    first, last, account = ask_date(start, "start"), ask_date(end, "end"), re.sub(r"\D", "", str(account or ""))

    def need(*names):
        missing = [n for n in names if v.get(n) in (None, "")]
        if missing:
            raise data.DataError(f"{operation} needs {', '.join(missing)}.")
        return [number(v[n], n) for n in names]

    def maybe(name, default=0):
        return number(v[name], name) if v.get(name) not in (None, "") else Decimal(default)
    if operation in LEDGER:
        if len(paths) != 1:
            raise data.DataError(f"{operation} needs one file: the journal (FEC).")
        lines = ledger(paths[0], sheet)
        if operation == "audit":
            tables, notes = audit(lines, first, last)
        elif operation in ("trial_balance", "account_ledger"):
            tables, notes = globals()[operation](lines, first, last, account)
        elif operation.startswith("aged"):
            tables, notes = aged(lines, last, operation.split("_")[1])
        else:
            tables, notes = globals()[operation](lines, first, last)
        return tables, [*lines.notes, *notes]
    if operation == "reconcile":
        if len(paths) != 2:
            raise data.DataError("reconcile needs two files: the journal or invoices first, then the bank statement or payments.")
        a, b = read(paths[0], sheet), read(paths[1])
        if first or last:
            for x in (a, b):
                x[:] = period(x, first, last)
        tables, notes = reconcile(a, b, [p.name for p in paths], account, int(maybe("days", 10)))
        return tables, [*a.notes, *b.notes, *notes]
    if operation == "loan":
        amount, rate = need("amount", "rate")
        months = int(need("months")[0] if v.get("months") else need("years")[0] * 12)
        return loan(amount, rate, months, maybe("insurance"), first)
    if operation == "depreciation":
        return depreciation(*need("amount", "years"), first, v.get("method") or "linear", maybe("residual"),
                            last.month if last else 12)
    if operation == "investment":
        return investment([number(f, "flows") for f in v.get("flows") or []], *need("rate"))
    if operation == "late_fee":
        amount, days = need("amount", "days")
        return late_fee(amount, number(v["rate"], "rate") if v.get("rate") not in (None, "") else None, days, last)
    if operation == "break_even":
        return break_even(*need("amount", "rate"))
    return savings(*need("amount", "rate", "years"), maybe("monthly"))
