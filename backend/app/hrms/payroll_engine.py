"""Deterministic payroll calculation.

Pure functions over Decimal. No database, no clock, no model: the same inputs always give the
same payslip, and every number has a line in `trace` that says how it was computed.

No AI model calculates, changes or approves any value produced here.

The statutory rules in DEFAULT_CONFIG are *sample* Indian rules for the demo organisation
(provident fund with a wage ceiling, employee state insurance threshold, state professional
tax slabs, a simplified new-regime income-tax projection). They are configuration, stored per
organisation, and must be checked against current law or a payroll provider before real use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

D = Decimal
ZERO = D("0")
RUPEE = D("1")
CENT = D("0.01")

DEFAULT_CONFIG: dict[str, Any] = {
    "rounding": "nearest_rupee",
    "pf": {"enabled": True, "employee_rate": "12", "employer_rate": "12", "wage_ceiling": "15000"},
    "esi": {"enabled": True, "employee_rate": "0.75", "employer_rate": "3.25", "gross_threshold": "21000"},
    # monthly gross >= threshold -> amount. Only states listed deduct professional tax.
    "professional_tax": {"KA": [["25000", "200"]], "MH": [["7500", "175"], ["10000", "200"]]},
    "income_tax": {
        "regime": "new",
        "standard_deduction": "75000",
        "slabs": [["400000", "0"], ["800000", "5"], ["1200000", "10"], ["1600000", "15"], ["2000000", "20"],
                  ["2400000", "25"], [None, "30"]],
        "rebate_limit": "1200000",
        "cess_rate": "4",
    },
    "_label": "Sample statutory rules for the demo organisation. Verify before real use.",
}


def money(x: Decimal) -> Decimal:
    return x.quantize(RUPEE, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ComponentDef:
    code: str
    name: str
    calc: str           # percent_of_ctc | percent_of_basic | fixed | balance
    value: Decimal      # percent or monthly amount
    taxable: bool = True


@dataclass(frozen=True)
class Adjustment:
    kind: str           # earning | deduction
    code: str
    name: str
    amount: Decimal
    taxable: bool = True


@dataclass(frozen=True)
class PayInput:
    employee_code: str
    annual_ctc: Decimal
    components: tuple[ComponentDef, ...]
    days_in_month: int
    lop_days: Decimal = ZERO
    state: str | None = None
    adjustments: tuple[Adjustment, ...] = ()
    months_remaining_in_fy: int = 12   # for the tax projection


@dataclass
class PayResult:
    lines: list[dict[str, Any]] = field(default_factory=list)
    gross: Decimal = ZERO
    total_deductions: Decimal = ZERO
    net_pay: Decimal = ZERO
    employer_contributions: Decimal = ZERO
    payable_days: Decimal = ZERO
    trace: list[str] = field(default_factory=list)

    def line(self, code: str) -> Decimal:
        return next((D(str(l["amount"])) for l in self.lines if l["code"] == code), ZERO)


def annual_income_tax(taxable_annual: Decimal, cfg: dict[str, Any], trace: list[str] | None = None) -> Decimal:
    """New-regime tax on annual taxable income (after standard deduction), with rebate and cess."""
    it = cfg["income_tax"]
    income = max(ZERO, taxable_annual - D(it["standard_deduction"]))
    tax, lower = ZERO, ZERO
    for upper, rate in it["slabs"]:
        top = D(upper) if upper is not None else None
        if income <= lower:
            break
        band = (min(income, top) if top is not None else income) - lower
        tax += band * D(rate) / 100
        if top is None:
            break
        lower = top
    if income <= D(it["rebate_limit"]):
        if trace is not None and tax > 0:
            trace.append(f"Tax rebate: taxable income {income:,.0f} ≤ {D(it['rebate_limit']):,.0f}, tax {tax:,.0f} → 0")
        tax = ZERO
    tax = tax * (1 + D(it["cess_rate"]) / 100)
    if trace is not None:
        trace.append(f"Annual tax projection: income {taxable_annual:,.0f} − standard deduction "
                     f"{D(it['standard_deduction']):,.0f} = {income:,.0f}; tax incl. {it['cess_rate']}% cess = {tax:,.0f}")
    return money(tax)


def calculate(inp: PayInput, cfg: dict[str, Any] | None = None) -> PayResult:
    cfg = cfg or DEFAULT_CONFIG
    r = PayResult()
    t = r.trace
    if inp.days_in_month <= 0:
        raise ValueError("days_in_month must be positive")
    if inp.lop_days < 0 or inp.lop_days > inp.days_in_month:
        raise ValueError("lop_days must be between 0 and days_in_month")
    monthly_ctc = inp.annual_ctc / 12
    t.append(f"Monthly CTC = {inp.annual_ctc:,.0f} / 12 = {monthly_ctc:,.2f}")

    # 1. full-month components (before loss of pay)
    full: dict[str, Decimal] = {}
    basic = ZERO
    for c in inp.components:
        if c.calc == "percent_of_ctc":
            amt = monthly_ctc * c.value / 100
        elif c.calc == "percent_of_basic":
            amt = basic * c.value / 100
        elif c.calc == "fixed":
            amt = c.value
        else:
            continue
        amt = money(amt)
        full[c.code] = amt
        if c.code == "BASIC":
            basic = amt
        t.append(f"{c.name}: {c.calc.replace('_', ' ')} {c.value.normalize():f} → {amt:,.0f}")

    pf = cfg.get("pf", {})
    employer_pf_full = ZERO
    if pf.get("enabled"):
        employer_pf_full = money(min(basic, D(pf["wage_ceiling"])) * D(pf["employer_rate"]) / 100)
        t.append(f"Employer PF (part of CTC) = {pf['employer_rate']}% × min(basic {basic:,.0f}, ceiling "
                 f"{D(pf['wage_ceiling']):,.0f}) = {employer_pf_full:,.0f}")
    balance_codes = [c for c in inp.components if c.calc == "balance"]
    if balance_codes:
        fixed_gross = money(monthly_ctc) - employer_pf_full
        bal = fixed_gross - sum(full.values(), ZERO)
        if bal < 0:
            raise ValueError(f"{inp.employee_code}: components exceed CTC by {-bal}")
        full[balance_codes[0].code] = bal
        t.append(f"{balance_codes[0].name} (balance) = monthly CTC {money(monthly_ctc):,.0f} − employer PF − other "
                 f"components = {bal:,.0f}")

    # 2. loss of pay
    payable = D(inp.days_in_month) - inp.lop_days
    ratio = payable / D(inp.days_in_month)
    r.payable_days = payable
    if inp.lop_days:
        t.append(f"Loss of pay: {inp.lop_days} of {inp.days_in_month} days; earnings × {payable}/{inp.days_in_month}")
    taxable_month = ZERO
    for c in inp.components:
        if c.code not in full:
            continue
        amt = money(full[c.code] * ratio)
        r.lines.append({"code": c.code, "name": c.name, "kind": "earning", "amount": str(amt)})
        r.gross += amt
        if c.taxable:
            taxable_month += amt
    for a in inp.adjustments:
        if a.kind == "earning":
            r.lines.append({"code": a.code, "name": a.name, "kind": "earning", "amount": str(money(a.amount))})
            r.gross += money(a.amount)
            if a.taxable:
                taxable_month += money(a.amount)
            t.append(f"One-off earning {a.name}: {money(a.amount):,.0f}")
    t.append(f"Gross earnings = {r.gross:,.0f}")

    # 3. statutory deductions
    deductions: list[tuple[str, str, Decimal]] = []
    basic_paid = money(basic * ratio)
    if pf.get("enabled"):
        pf_wage = min(basic_paid, D(pf["wage_ceiling"]))
        emp_pf = money(pf_wage * D(pf["employee_rate"]) / 100)
        er_pf = money(pf_wage * D(pf["employer_rate"]) / 100)
        deductions.append(("PF", "Provident fund (employee)", emp_pf))
        r.employer_contributions += er_pf
        t.append(f"PF: {pf['employee_rate']}% × min(basic paid {basic_paid:,.0f}, {D(pf['wage_ceiling']):,.0f}) = "
                 f"{emp_pf:,.0f} (employer also {er_pf:,.0f})")
    esi = cfg.get("esi", {})
    if esi.get("enabled") and r.gross <= D(esi["gross_threshold"]):
        e_emp = (r.gross * D(esi["employee_rate"]) / 100).quantize(RUPEE, rounding="ROUND_CEILING")
        e_er = (r.gross * D(esi["employer_rate"]) / 100).quantize(RUPEE, rounding="ROUND_CEILING")
        deductions.append(("ESI", "Employee state insurance", e_emp))
        r.employer_contributions += e_er
        t.append(f"ESI applies (gross ≤ {D(esi['gross_threshold']):,.0f}): {esi['employee_rate']}% = {e_emp:,.0f}")
    slabs = (cfg.get("professional_tax") or {}).get(inp.state or "", [])
    pt = ZERO
    for threshold, amount in slabs:
        if r.gross >= D(threshold):
            pt = D(amount)
    if pt:
        deductions.append(("PT", "Professional tax", pt))
        t.append(f"Professional tax ({inp.state}) = {pt:,.0f}")
    if cfg.get("income_tax"):
        annual_taxable = taxable_month * 12
        tax = annual_income_tax(annual_taxable, cfg, t)
        monthly_tds = money(tax / 12)
        if monthly_tds:
            deductions.append(("TDS", "Income tax (TDS)", monthly_tds))
            t.append(f"TDS this month = annual projection {tax:,.0f} / 12 = {monthly_tds:,.0f} (simplified projection)")
    for a in inp.adjustments:
        if a.kind == "deduction":
            deductions.append((a.code, a.name, money(a.amount)))
            t.append(f"One-off deduction {a.name}: {money(a.amount):,.0f}")
    for code, name, amt in deductions:
        r.lines.append({"code": code, "name": name, "kind": "deduction", "amount": str(amt)})
        r.total_deductions += amt
    r.net_pay = r.gross - r.total_deductions
    if r.net_pay < 0:
        raise ValueError(f"{inp.employee_code}: deductions exceed gross pay")
    t.append(f"Net pay = gross {r.gross:,.0f} − deductions {r.total_deductions:,.0f} = {r.net_pay:,.0f}")
    return r


def merged_config(org_settings: dict[str, Any] | None) -> dict[str, Any]:
    cfg = {k: v for k, v in DEFAULT_CONFIG.items()}
    for k, v in ((org_settings or {}).get("payroll") or {}).items():
        cfg[k] = v
    return cfg
