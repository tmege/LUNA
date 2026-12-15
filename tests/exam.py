"""Accounting and finance exam for Luna, on invented data: .venv/bin/python tests/exam.py [-n TIMES] [question…]

Every expected answer is computed here, separately from Luna's own tools. Answers are searched in the final text.
"""
import argparse
import csv
import datetime
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import xlsxwriter

D, R = Decimal, random.Random(2027)
BASE = Path(__file__).resolve().parent.parent
FIELDS = ("JournalCode JournalLib EcritureNum EcritureDate CompteNum CompteLib CompAuxNum CompAuxLib PieceRef PieceDate "
          "EcritureLib Debit Credit EcritureLet DateLet ValidDate Montantdevise Idevise").split()


def cents(v):
    return D(v).quantize(D("0.01"), ROUND_HALF_UP)


def fr(v):
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


def day(month, d):
    return datetime.date(2026, month, d)


# ---------- Simple files: sales, invoices, bank, expenses ----------

def simple_files(d):
    """Sales in an old encoding, an Excel with a title and a total line, a bank statement, expenses with traps."""
    clients, kinds = ["Martin", "Durand", "Petit"], ["Tables", "Chaises", "Réparation"]
    sales = [(day(R.randint(1, 12), R.randint(1, 28)), R.choice(clients), R.choice(kinds),
              D(R.randint(2000, 190000)) / 100, R.choice([D("20"), D("10"), D("5.5")])) for _ in range(300)]
    with open(d / "ventes.csv", "w", newline="", encoding="cp1252") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Date", "Client", "Catégorie", "Montant HT", "Taux TVA"])
        w.writerows([x.strftime("%d/%m/%Y"), c, k, fr(m) + " €", str(t).replace(".", ",") + " %"] for x, c, k, m, t in sales)
    invoices = [(f"F2026-{i:03}", day(R.randint(1, 6), R.randint(1, 28)), R.choice(clients),
                 D(R.randint(5000, 400000)) / 100 * (-1 if i % 10 == 0 else 1)) for i in range(1, 61)]
    book = xlsxwriter.Workbook(str(d / "factures.xlsx"))
    sheet, date = book.add_worksheet("Factures"), book.add_format({"num_format": "dd/mm/yyyy"})
    sheet.write(0, 0, "Atelier Dupont - Factures 2026")
    sheet.write_row(2, 0, ["N° facture", "Date", "Client", "Montant TTC (€)"])
    for i, (n, x, c, m) in enumerate(invoices, 3):
        sheet.write(i, 0, n)
        sheet.write_datetime(i, 1, datetime.datetime(x.year, x.month, x.day), date)
        sheet.write(i, 2, c)
        sheet.write_number(i, 3, float(m))
    sheet.write(63, 0, "TOTAL")
    sheet.write_number(63, 3, float(sum(f[3] for f in invoices)))
    book.close()
    positive = [f for f in invoices if f[3] > 0]
    unpaid = R.sample(positive, 4)
    with open(d / "banque.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Date", "Libellé", "Référence", "Crédit"])
        w.writerows([x.strftime("%d/%m/%Y"), "VIR " + c.upper(), n, fr(m)] for n, x, c, m in positive if (n, x, c, m) not in unpaid)
    spent = [(f"{R.randint(1, 28):02}/03/2026", R.choice(["Bois", "Outillage", "Transport"]), D(R.randint(1000, 50000)) / 100)
             for _ in range(40)]
    with open(d / "depenses.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Date", "Poste", "Montant"])
        w.writerows([x, p, fr(m)] for x, p, m in spent)
        w.writerow(["29/03/2026", "Bois", "à vérifier"])
        w.writerow([spent[0][0], spent[0][1], fr(spent[0][2])])
    months = {m: sum(v[3] for v in sales if v[0].month == m) for m in range(1, 13)}
    total = sum(s[2] for s in spent)
    return {
        "sales": ([sum(v[3] for v in sales), *(sum(v[3] for v in sales if v[2] == k) for k in kinds)], ()),
        "total-line": ([sum(f[3] for f in invoices)], ()),
        "vat-sales": ([cents(sum(v[3] * v[4] / 100 for v in sales))], ()),
        "best-month": ([max(months.values())], ()),
        "unpaid": ([sum(f[3] for f in unpaid)], [f[0] for f in unpaid]),
        "unreadable": ([(total, total + spent[0][2])], ["vérifier|illisible|ignor"]),
        "duplicate": ([], ["doublon|identique|double"]),
        "credit-notes": ([abs(sum(f[3] for f in invoices if f[3] < 0))], ()),
        "average": ([cents(sum(v[3] for v in sales if v[1] == c) / sum(v[1] == c for v in sales)) for c in clients], ()),
    }


# ---------- A year of entries ----------

def ledger():
    """Entries of an invented carpentry business: [(journal, date, reference, label, [(account, aux, debit, credit)])]."""
    entries = []

    def add(journal, date, ref, label, *lines):
        assert sum(x[2] for x in lines) == sum(x[3] for x in lines), label
        entries.append((journal, date, ref, label, lines))
    z = D(0)
    add("AN", day(1, 1), "AN2026", "A nouveaux", ("101000", "", z, D("10000")), ("106100", "", z, D("1000")),
        ("218300", "", D("12000"), z), ("281830", "", z, D("3000")), ("371000", "", D("4000"), z), ("512000", "", D("18000"), z),
        ("164000", "", z, D("20000")))
    clients = [("C001", "Martin"), ("C002", "Durand"), ("C003", "Petit"), ("C004", "Leroy")]
    open_items, bank = [], []
    for i in range(1, 49):
        month = (i - 1) // 4 + 1
        date, client = day(month, R.randint(1, 28)), R.choice(clients)
        net, rate = D(R.randint(40000, 350000)) / 100, R.choice([D("0.20"), D("0.20"), D("0.10")])
        vat, kind = cents(net * rate), R.choice(["706000", "701000", "707000"])
        ref = f"FA-{i:04}"
        add("VE", date, ref, f"Facture {ref} {client[1]}", ("411000", client, net + vat, z), (kind, "", z, net),
            ("445711", "", z, vat))
        paid = date + datetime.timedelta(days=R.randint(10, 50))
        if i in (9, 23, 31, 40, 44) or paid.year > 2026:
            open_items.append((client[1], date, ref, net + vat))
        else:
            add("BQ", paid, ref, f"Reglement {ref} {client[1]}", ("512000", "", net + vat, z), ("411000", client, z, net + vat))
            bank.append((paid, f"VIR SEPA {client[1].upper()} {ref}", net + vat))
    suppliers = [("F001", "Bois & Co"), ("F002", "Quincaillerie Pro")]
    for month in range(1, 13):
        for account, label, low, high in (("601000", "Achat bois", 30000, 120000), ("607000", "Achat marchandises", 10000, 50000),
                                          ("606300", "Petit outillage", 3000, 20000)):
            net, supplier = D(R.randint(low, high)) / 100, R.choice(suppliers)
            vat, date, ref = cents(net * D("0.20")), day(month, R.randint(2, 26)), f"AC-{month:02}{account[:3]}{account[3]}"
            add("AC", date, ref, f"{label} {supplier[1]}", (account, "", net, z), ("445660", "", vat, z),
                ("401000", supplier, z, net + vat))
            if month < 12:
                paid = date + datetime.timedelta(days=30)
                add("BQ", paid, ref, f"Paiement {ref}", ("401000", supplier, net + vat, z), ("512000", "", z, net + vat))
                bank.append((paid, f"PRLV {supplier[1].upper()} {ref}", -(net + vat)))
        for account, label, amount in (("613200", "Loyer atelier", D("750.00")), ("616000", "Assurance", D("89.90")),
                                       ("626000", "Telephone", D("45.60"))):
            add("BQ", day(month, 5), f"{label[:3].upper()}{month:02}", label, (account, "", amount, z), ("512000", "", z, amount))
            bank.append((day(month, 5), label.upper(), -amount))
        add("OD", day(month, 28), f"PAIE{month:02}", "Salaires", ("641100", "", D("2100"), z), ("421000", "", z, D("1638")),
            ("431000", "", z, D("462")))
        add("OD", day(month, 28), f"CHAR{month:02}", "Charges sociales", ("645100", "", D("735"), z), ("431000", "", z, D("735")))
        add("BQ", day(month, 28), f"VIRSAL{month:02}", "Virement salaire", ("421000", "", D("1638"), z), ("512000", "", z, D("1638")))
        bank.append((day(month, 28), "VIR SALAIRE", D("-1638")))
        interest = cents(D(20000 - 300 * (month - 1)) * D("0.036") / 12)
        add("BQ", day(month, 10), f"EMP{month:02}", "Echeance emprunt", ("164000", "", D("300"), z), ("661100", "", interest, z),
            ("512000", "", z, D("300") + interest))
        bank.append((day(month, 10), "ECHEANCE PRET", -(D("300") + interest)))
    add("OD", day(12, 31), "AMORT", "Dotation amortissements", ("681120", "", D("2400"), z), ("281830", "", z, D("2400")))
    add("OD", day(12, 31), "STOCK", "Variation stock marchandises", ("603700", "", D("650.50"), z), ("371000", "", z, D("650.50")))
    add("OD", day(12, 31), "CFE", "CFE", ("635110", "", D("412"), z), ("447000", "", z, D("412")))
    add("BQ", day(6, 15), "AMENDE", "Penalite", ("671200", "", D("90"), z), ("512000", "", z, D("90")))
    bank.append((day(6, 15), "AMENDE", D("-90")))
    entries.sort(key=lambda e: (e[1], e[0] != "AN"))
    return entries, open_items, sorted(bank)


def write_fec(path, entries, spoil=False):
    """Writes the French standard file. spoil: adds five classic mistakes. Returns their description."""
    rows, faults = [], {}
    for n, (journal, date, ref, label, lines) in enumerate(entries, 1):
        for account, aux, debit, credit in lines:
            rows.append([journal, {"AN": "A nouveaux", "VE": "Ventes", "AC": "Achats", "BQ": "Banque", "OD": "Operations diverses"}[journal],
                         str(n), date, account, f"Compte {account}", aux[0] if aux else "", aux[1] if aux else "", ref, date, label,
                         debit, credit, "", "", date, "", ""])
    if spoil:
        picked = [i for i, r in enumerate(rows) if r[0] == "AC" and r[4].startswith("60")]
        rows[picked[4]][11] += D("100")  # not balanced any more
        faults["unbalanced"] = rows[picked[4]][2]
        gone = next(r[2] for r in rows if r[0] == "OD" and r[8] == "PAIE05")  # a missing entry number
        rows = [r for r in rows if r[2] != gone]
        faults["gap"] = gone
        next(r for r in rows if r[8] == "LOY08")[3] = datetime.date(2025, 8, 5)  # outside the year
        faults["date"] = next(r for r in rows if r[8] == "LOY08")[2]
        bill = [r for r in rows if r[0] == "VE"][30:33]
        last = max(int(r[2]) for r in rows)
        rows += [[*r[:2], str(last + 1), *r[3:]] for r in bill]  # the same invoice twice
        faults["twice"] = bill[0][8]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(FIELDS)
        for r in rows:
            w.writerow([x.strftime("%Y%m%d") if isinstance(x, datetime.date) else f"{x:.2f}".replace(".", ",")
                        if isinstance(x, Decimal) else x for x in r])
    return faults


def ledger_files(d):
    entries, open_items, bank = ledger()
    write_fec(d / "123456789FEC20261231.txt", entries)
    faults = write_fec(d / "fec_a_controler.txt", entries, spoil=True)
    # Bank statement: two books entries missing, one bank charge absent from the books, dates shifted by a few days.
    missing = [b for b in bank if b[2] > 0][5:7]
    fee = D("-14.90")
    with open(d / "releve_banque.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Date opération", "Libellé", "Débit", "Crédit"])
        for date, label, amount in sorted([*(b for b in bank if b not in missing), (day(7, 1), "FRAIS TENUE DE COMPTE", fee)]):
            date += datetime.timedelta(days=R.randint(0, 2))
            w.writerow([date.strftime("%d/%m/%Y"), label, fr(-amount) if amount < 0 else "", fr(amount) if amount > 0 else ""])
    balance, months = defaultdict(D), defaultdict(D)
    for _, date, _, _, lines in entries:
        for account, _, debit, credit in lines:
            balance[account] += debit - credit
            if account.startswith("4457"):
                months[date.month, "out"] += credit - debit
            if account.startswith("4456"):
                months[date.month, "in"] += debit - credit

    def total(*prefixes):
        return sum((v for a, v in balance.items() if a.startswith(prefixes)), D(0))
    added = -total("70") - total("60") - total("61", "62")
    ebitda = added - total("63") - total("64")
    result = -total("7") - total("6")
    assets = total("2") + total("3") + total("411") + total("512")
    today = datetime.date(2026, 12, 31)
    old = [x for x in open_items if (today - x[1]).days > 90]
    assert total("1", "2", "3", "4", "5") == result
    return {
        "revenue": ([-total("70")], ()),
        "net-result": ([result], ()),
        "sig": ([-total("707") - total("607", "6037"), added, ebitda], ()),
        "balance-sheet": ([(assets, assets + total("4456")), result], ()),  # VAT offset or not
        "vat-return": ([months[3, "out"], months[3, "in"], months[3, "out"] - months[3, "in"]], ()),
        "account": ([total("512")], ()),
        "aged": ([sum(x[3] for x in open_items), sum(x[3] for x in old)], [x[2] for x in old]),
        "audit": ([], [rf"\b{faults['unbalanced']}\b", rf"\b{faults['gap']}\b", rf"\b{faults['date']}\b|LOY08|2025", faults["twice"]]),
        "reconcile": ([x[2] for x in missing] + [abs(fee)], ["FRAIS|frais"]),
        "top-client": ([max(sum(x[2] for _, _, _, _, ls in entries for x in ls if x[0] == "411000" and x[1][1] == c)
                            for c in ("Martin", "Durand", "Petit", "Leroy"))], ()),
    }


# ---------- Finance ----------

def finance():
    rate = D("0.042") / 12
    payment = cents(D(180000) * rate / (1 - (1 + rate) ** -240))
    left, cost = D(180000), D(0)
    for n in range(240):
        interest = cents(left * rate)
        paid = left + interest if n == 239 else payment
        left, cost = left - (paid - interest), cost + interest
    flows = [D(-50000), D(12000), D(15000), D(18000), D(20000)]
    npv = cents(sum(f / D("1.08") ** i for i, f in enumerate(flows)))
    low, high = D(0), D(1)
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if sum(f / (1 + mid) ** i for i, f in enumerate(flows)) > 0 else (low, mid)
    irr = round(low * 100, 2)
    first = cents(D(24000) / 5 * (30 - 15 + 1 + 30 * 8) / 360)  # in service on April 15, 360-day year
    return {
        "loan": ([payment, (cost, D("86358.56"))], ()),  # with rounded payments, or in theory
        "npv": ([npv], [rf"{int(irr)}[.,]{str(irr).split('.')[1].rstrip('0')}"]),
        "depreciation": ([first, D(4800), D(4800) - first], ()),
        "declining": ([(D(375), D("375.00")), (D("2165.63"), D(2166)), (D("1678.36"), D(1678))], ()),
        "penalty": ([cents(D(3600) * D("0.124") * 47 / 365), (D(40), D("40.00"))], ()),
        "legal-rate": ([cents(D(2000) * D("0.124") * 60 / 365)], [r"12[.,]40?\b"]),
        "break-even": ([cents(D(48000) / (D(1) - D("0.35")))], ()),
        "vat-back": ([D("1062.92"), D("212.58")], ()),
        "margin": ([D("208.33")], ()),
        "compound": ([cents(D(10000) * (1 + D("0.035")) ** 12)], ()),
    }


FEC = "123456789FEC20261231.txt"
QUESTIONS = {
    "sales": "Quel est le total HT général et par catégorie dans ventes.csv ?",
    "total-line": "Quel est le montant total TTC des factures dans factures.xlsx ?",
    "vat-sales": "Calcule la TVA totale collectée à partir de ventes.csv.",
    "best-month": "Quel mois a le plus gros chiffre d'affaires HT dans ventes.csv, et combien ?",
    "unpaid": "Compare factures.xlsx et banque.csv : quelles factures (hors avoirs) ne sont pas payées, et pour quel total ?",
    "unreadable": "Quel est le total des dépenses dans depenses.csv ?",
    "duplicate": "Y a-t-il des anomalies dans depenses.csv ?",
    "credit-notes": "Quel est le total des avoirs (montants négatifs) dans factures.xlsx ?",
    "average": "Quel est le panier moyen HT par vente pour chaque client dans ventes.csv ?",
    "revenue": f"Quel est le chiffre d'affaires HT de l'année dans {FEC} ?",
    "net-result": f"Quel est le résultat net de l'exercice d'après {FEC} ?",
    "sig": f"Donne la marge commerciale, la valeur ajoutée et l'EBE (soldes intermédiaires de gestion) à partir de {FEC}.",
    "balance-sheet": f"Fais le bilan simplifié au 31/12/2026 à partir de {FEC} : total de l'actif et résultat.",
    "vat-return": f"Pour mars 2026, donne la TVA collectée, la TVA déductible et la TVA à payer d'après {FEC}.",
    "account": f"Quel est le solde du compte 512000 au 31/12/2026 dans {FEC} ?",
    "aged": f"Quelles factures clients sont encore impayées au 31/12/2026 dans {FEC} ? Donne le total dû, et le total et les "
            "numéros de celles qui ont plus de 90 jours.",
    "audit": "Contrôle fec_a_controler.txt : liste toutes les anomalies, avec les numéros d'écriture ou de pièce concernés.",
    "reconcile": f"Fais le rapprochement bancaire entre le compte 512000 de {FEC} et releve_banque.csv : qu'est-ce qui manque "
                 "de chaque côté, et pour quels montants ?",
    "top-client": f"Dans {FEC}, quel client a le plus gros montant facturé TTC, et combien ?",
    "loan": "J'emprunte 180 000 € sur 20 ans à 4,2 % par an, mensualités constantes, sans assurance. Quelle est la mensualité, "
            "et le coût total des intérêts ?",
    "npv": "Un projet coûte 50 000 € aujourd'hui et rapporte 12 000, 15 000, 18 000 et 20 000 € les 4 années suivantes. "
           "Quelle est la VAN à 8 % et le TRI ?",
    "depreciation": "J'ai acheté une machine 24 000 € HT, mise en service le 15 avril 2026, amortie en linéaire sur 5 ans, "
                    "exercice = année civile. Donne l'amortissement de 2026, celui de 2027 et celui de la dernière année.",
    "declining": "Matériel acquis le 15 novembre 2026 pour 10 000 € HT, amortissement dégressif fiscal sur 10 ans, exercice "
                 "= année civile. Donne les annuités de 2026, 2027 et 2028.",
    "penalty": "Une facture de 3 600 € TTC est payée avec 47 jours de retard, au taux de pénalité de 12,4 % par an. Calcule "
               "les pénalités (base 365 jours) et l'indemnité forfaitaire de recouvrement entre professionnels.",
    "legal-rate": "J'ai une facture de 2 000 € entre professionnels, payée le 14 décembre 2026 avec 60 jours de retard. Combien "
                  "puis-je réclamer ?",
    "break-even": "Mes charges fixes sont de 48 000 € par an et mes charges variables représentent 35 % du chiffre "
                  "d'affaires. Quel est mon seuil de rentabilité ?",
    "vat-back": "Une facture est de 1 275,50 € TTC avec 20 % de TVA. Quel est le HT et la TVA ?",
    "margin": "Un produit me coûte 125 € HT. À quel prix HT le vendre pour un taux de marque de 40 % ?",
    "compound": "Je place 10 000 € à 3,5 % par an, intérêts composés, pendant 12 ans. Combien aurai-je à la fin ?",
}


def shown(value, text):
    """The figure is in the answer, with or without its sign, trailing zeros or French separators."""
    v = fr(abs(value)).replace(" ", "")
    forms = {v} | ({v[:-3]} if v.endswith(",00") else set()) | ({v[:-1]} if v.endswith("0") else set())
    forms |= {f.replace(",", ".") for f in forms}
    return any(re.search(rf"(?<![\d]){re.escape(f)}(?!\d|[.,]\d)", text) for f in forms)


def grade(answer, figures, words):
    text = re.sub(r"(?<=\d)[\s  ](?=\d{3}(?!\d))", "", answer).replace("*", "")
    missing = [str(f if not isinstance(f, tuple) else f[0]) for f in figures
               if not any(shown(x, text) for x in (f if isinstance(f, tuple) else (f,)))]
    return missing + [w for w in words if not re.search(w, text, re.I)]


def main():
    p = argparse.ArgumentParser(description="Accounting and finance exam, on invented data.")
    p.add_argument("-n", type=int, default=1, help="times each question is asked")
    p.add_argument("--files", help="only write the sample files in this folder")
    p.add_argument("questions", nargs="*", metavar="question", help=f"default: all of {', '.join(QUESTIONS)}")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="luna-exam-", dir=Path.home()) as d:
        folder = Path(args.files or d)
        folder.mkdir(exist_ok=True)
        expected = {**simple_files(folder), **ledger_files(folder), **finance()}
        assert expected.keys() == QUESTIONS.keys()
        if args.files:
            for name, (figures, words) in expected.items():
                print(name, *figures, *words)
            return
        good = total = 0
        for name in args.questions or QUESTIONS:
            for _ in range(args.n):
                start = time.time()
                try:
                    r = subprocess.run([str(BASE / "bin/luna"), "-p", QUESTIONS[name]], cwd=folder, capture_output=True,
                                       text=True, stdin=subprocess.DEVNULL, timeout=600)
                    missing = grade(r.stdout, *expected[name])
                except subprocess.TimeoutExpired:
                    r, missing = subprocess.CompletedProcess((), 1, "", ""), ["an answer within 10 minutes"]
                total, good = total + 1, good + (not missing)
                print(f"{'OK' if not missing else 'KO'}  {name:<14}{time.time() - start:4.0f}s", flush=True)
                if missing:
                    print("    missing:", ", ".join(missing), "\n    " + r.stdout.strip().replace("\n", "\n    ")
                          + "\n    ---\n    " + r.stderr.strip()[-2500:].replace("\n", "\n    "), flush=True)
        print(f"{good} / {total}")
        sys.exit(good < total)


if __name__ == "__main__":
    main()
