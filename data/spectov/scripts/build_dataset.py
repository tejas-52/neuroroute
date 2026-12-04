"""Regenerates every SpectoV output. Usage: python3 build_dataset.py"""
import csv
import json
import os
from collections import Counter

import spectov_data as D
import derive as X
import benchmark as B
import kb as K

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)                       # data/spectov
ROOT = os.path.dirname(os.path.dirname(OUT))      # neuroroute project root
BENCH = os.path.join(ROOT, "benchmark")


def write_csv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cols = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main():
    checks = X.validate()
    fin = X.financial_values()
    emp_rows, emp, _ = X.table_employees()
    esg_rows, _ = X.build_esg_rows(fin, emp)
    tables = {
        "01_company": X.table_company(),
        "02_financials": X.table_financials(),
        "03_employees": emp_rows,
        "04_products": X.table_products(),
        "05_projects": X.table_projects(),
        "05b_project_revenue_allocation": [
            {**X.common(f"ALLOC-{a['project_id']}-{X.fy_short(a['fiscal_year'])}", "MOCK_SYNTHETIC", "SYNTHETIC"), **a}
            for a in X.project_allocation()],
        "06_esg": esg_rows,
        "07_governance": X.table_governance(),
        "08_documents": X.table_documents(),
    }
    seeds, items = B.build()
    tables["09_benchmark_seed_questions"] = seeds

    for name, rows in tables.items():
        write_csv(os.path.join(OUT, "tables", f"{name}.csv"), rows)

    # evidence IDs must resolve
    known = {r.get("record_id") for rows in tables.values() for r in rows}
    bad = [(q["id"], e) for q in seeds + items for e in filter(None, q["evidence_ids"].split(";")) if e not in known]
    assert not bad, bad[:10]
    checks.append(f"All benchmark evidence IDs resolve to dataset records ({len(seeds) + len(items)} questions)")

    # knowledge base
    docs = K.docs()
    assert set(docs) == {d[0] for d in D.DOCS}
    chunks = []
    for did, text in docs.items():
        with open(os.path.join(OUT, "kb", f"{did}.md"), "w", encoding="utf-8") as f:
            f.write(text)
        d = next(x for x in D.DOCS if x[0] == did)
        body = text.split("---\n", 2)[2]
        for i, part in enumerate([p for p in body.split("\n## ") if p.strip()], 1):
            chunks.append({"chunk_id": f"{did}-C{i:02d}", "document_id": did, "title": d[1],
                           "data_status": d[3], "text": part.strip() if i == 1 else "## " + part.strip()})
    with open(os.path.join(OUT, "kb", "chunks.jsonl"), "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    for c in chunks:
        if c["data_status"] == "MOCK_SYNTHETIC":
            assert "SYNTHETIC" in docs[c["document_id"]]
    checks.append(f"Every synthetic KB document carries the SYNTHETIC banner ({len(chunks)} chunks)")

    # benchmark files
    os.makedirs(BENCH, exist_ok=True)
    allq = [{**s, "benchmark_type": "seed"} for s in seeds] + items
    with open(os.path.join(BENCH, "spectov_benchmark.jsonl"), "w", encoding="utf-8") as f:
        for q in allq:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    write_csv(os.path.join(BENCH, "spectov_benchmark.csv"), [{k: q.get(k, "") for k in allq[-1].keys()} for q in allq])

    # one JSON bundle
    bundle = {"dataset": "SpectoV for NeuroRoute", "version": D.DATASET_VERSION, "created_at": D.CREATED_AT,
              "status_vocabulary": D.__doc__, "tables": tables}
    with open(os.path.join(OUT, "spectov_dataset.json"), "w", encoding="utf-8") as f:
        json.dump(bundle, f, ensure_ascii=False, indent=1, default=str)

    # Excel workbook
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "README"
    readme = [
        ["SpectoV dataset for NeuroRoute", f"v{D.DATASET_VERSION}, built {D.CREATED_AT}"],
        ["Rule", "MOCK_SYNTHETIC values are fictional and created for NeuroRoute testing. They are not SpectoV records."],
        ["Rule", "PUBLICLY_REPORTED values were carried forward from public sources; WEB_CONFIRMED ones were seen on a live SpectoV page on the checked_on date."],
        ["Rule", "All amounts are INR. FY 2024-25 is a partial year from 27 June 2024 to 31 March 2025."],
        ["Rule", "Regenerate everything with scripts/build_dataset.py; edit values only in scripts/spectov_data.py."],
        [], ["Consistency checks passed"]] + [["✓", c] for c in checks]
    for r in readme:
        ws.append(r)
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 120
    fills = {"MOCK_SYNTHETIC": "FFF4E5", "PUBLICLY_REPORTED": "E8F5E9", "NOT_APPLICABLE": "F0F0F0",
             "PENDING_RETRIEVAL": "E3F2FD", "DERIVED_FROM_PUBLIC": "E8F5E9", "PUBLIC_ESTIMATE": "E8F5E9"}
    sheets = dict(tables)
    sheets["10_benchmark"] = allq
    for name, rows in sheets.items():
        s = wb.create_sheet(name[:31])
        cols = list(rows[-1].keys())
        s.append(cols)
        for c in s[1]:
            c.font = Font(bold=True)
        st_col = cols.index("data_status") + 1 if "data_status" in cols else None
        for r in rows:
            s.append([r.get(c, "") if not isinstance(r.get(c), bool) else str(r.get(c)) for c in cols])
            if st_col:
                st = r["data_status"]
                if st in fills:
                    for c in s[s.max_row]:
                        c.fill = PatternFill("solid", fgColor=fills[st])
        s.freeze_panes = "A2"
        s.auto_filter.ref = s.dimensions
        for i, c in enumerate(cols, 1):
            width = max(len(str(c)), *(len(str(r.get(c, ""))) for r in rows[:200]))
            s.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 60)
    wb.save(os.path.join(OUT, "spectov_dataset.xlsx"))

    summary = {
        "tables": {k: len(v) for k, v in tables.items()},
        "benchmark_total": len(allq),
        "benchmark_by_type": dict(Counter(q["benchmark_type"] for q in allq)),
        "benchmark_by_difficulty": dict(Counter(q["difficulty"] for q in allq)),
        "benchmark_by_tier": dict(sorted(Counter(q["complexity_tier"] for q in allq).items())),
        "benchmark_by_trust": dict(Counter(q["trust_label"] for q in allq)),
        "benchmark_unanswerable": sum(not q["answerable"] for q in allq),
        "kb_documents": len(docs), "kb_chunks": len(chunks),
        "checks": checks,
    }
    with open(os.path.join(OUT, "build_summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
