import re
from decimal import Decimal, InvalidOperation

NUM = r"\d+(?:,\d{3})*(?:\.\d{1,2})?|\d+"
LINE = re.compile(rf"^(?P<name>[A-Za-z][A-Za-z0-9 .,()/%\-]*?)\s+(?P<qty>\d+)\s+(?P<rate>{NUM})\s+(?P<amt>{NUM})\s*$")
TOTAL = re.compile(rf"^(?:grand\s*total|net\s*(?:amount|payable)|total\s*amount|bill\s*total|total)\s*[:.\-]?\s*(?:rs\.?|₹)?\s*(?P<v>{NUM})\s*$", re.IGNORECASE)
BILLNO = re.compile(r"bill\s*(?:no|number)\.?\s*[:.\-]?\s*([A-Za-z0-9\-/]+)", re.IGNORECASE)
DATE = re.compile(r"(?:date|dt)\s*[:.\-]?\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)

def D(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None

def parse_bill(lines: list[str]) -> dict:
    items, total, bill_no, bdate = [], None, None, None
    for ln in (" ".join(x.split()) for x in lines):
        if m := TOTAL.match(ln):
            total = D(m.group("v")); continue
        if m := LINE.match(ln):
            items.append({"raw_text": ln, "name": m.group("name").strip(), "qty": int(m.group("qty")),
                          "unit_price": D(m.group("rate")), "amount": D(m.group("amt"))}); continue
        if (m := BILLNO.search(ln)) and not bill_no:
            bill_no = m.group(1)
        if (m := DATE.search(ln)) and not bdate:
            bdate = m.group(1)
    return {"items": items, "grand_total": total, "bill_no": bill_no, "bill_date": bdate}

def check(bill: dict, line_tol: Decimal = Decimal("0.51"), total_tol: Decimal = Decimal("1.00")) -> dict:
    """Arithmetic only. Flags are prompts to compare with the printed bill, not accusations."""
    flags = []
    s = Decimal(0)
    for i, it in enumerate(bill["items"]):
        it["flags"] = []
        if it["unit_price"] is not None and it["amount"] is not None:
            exp = it["unit_price"] * it["qty"]
            if abs(exp - it["amount"]) > line_tol:
                it["flags"].append(f"line_total_differs (qty x rate = {exp}, printed {it['amount']})")
        if it["amount"] is not None:
            s += it["amount"]
        flags += [f"line {i + 1}: {f}" for f in it["flags"]]
    bill["recalculated_total"] = s
    if bill["grand_total"] is None:
        flags.append("grand_total_not_found")
    elif abs(s - bill["grand_total"]) > total_tol:
        flags.append(f"sum_of_lines_differs_from_printed_total (lines {s}, printed {bill['grand_total']})")
    bill["flags"] = flags
    bill["note"] = "Differences may come from discounts, tax or rounding not shown on the lines. Please compare with the printed bill."
    return bill
