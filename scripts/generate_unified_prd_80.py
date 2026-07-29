#!/usr/bin/env python3
"""Generate a unified review page for the PRD-description tickets."""
import csv
import html
import urllib.parse
from pathlib import Path

from app.jira_client import api_get


KEYS = [
    "YOBO-2208", "YOBO-1867", "YOBO-1256", "YOBO-790", "YOBO-772",
    "YOBO-2590", "YOBO-1921", "YOBO-1170", "YOBO-2935", "YOBO-3000",
    "YOBO-2312", "YOBO-2295", "YOBO-2153", "YOBO-1392", "YOBO-1416",
    "YOBO-832", "YOBO-1252", "YOBO-2362", "YOBO-847", "YOBO-849",
    "YOBO-2285", "YOBO-2601", "YOBO-1868", "YOBO-1662", "YOBO-1874",
    "YOBO-2368", "YOBO-2163", "YOBO-1493", "YOBO-1783", "YOBO-2281",
    "YOBO-781", "YOBO-803", "YOBO-1905", "YOBO-1178", "YOBO-1391",
    "YOBO-1984", "YOBO-2287", "YOBO-1410", "YOBO-1694", "YOBO-1527",
    "YOBO-916", "YOBO-1445", "YOBO-1090", "YOBO-1156", "YOBO-1118",
    "YOBO-1613", "YOBO-1736", "YOBO-1154", "YOBO-2657", "YOBO-861",
    "YOBO-2012", "YOBO-1609", "YOBO-798", "YOBO-1203", "YOBO-827",
    "YOBO-1044", "YOBO-2283", "YOBO-2272", "YOBO-1802", "YOBO-763",
    "YOBO-1492", "YOBO-1596", "YOBO-2660", "YOBO-2069", "YOBO-2979",
    "YOBO-2322", "YOBO-1355", "YOBO-1193", "YOBO-851", "YOBO-1844",
    "YOBO-1429", "YOBO-1369", "YOBO-891", "YOBO-2668", "YOBO-1093",
    "YOBO-3078", "YOBO-2698", "YOBO-2471", "YOBO-2537", "YOBO-2936",
]

NEW_CODE_BASED = {"YOBO-3078", "YOBO-2698", "YOBO-2471", "YOBO-2537", "YOBO-2936"}
REWRITTEN_CODE_BASED = set(KEYS) - NEW_CODE_BASED


def batch_label(key):
    if key in REWRITTEN_CODE_BASED:
        return "Code-based rewrite"
    if key in NEW_CODE_BASED:
        return "Code-based new"
    return "Earlier PRD batch"


def main():
    jql = f"key in ({', '.join(KEYS)})"
    fields = "summary,status,assignee,issuetype,components,attachment,description"
    data = api_get(
        "/rest/api/2/search?"
        + urllib.parse.urlencode({"jql": jql, "maxResults": len(KEYS), "fields": fields})
    )
    issues_by_key = {issue["key"]: issue for issue in data.get("issues", [])}

    rows = []
    removed = []
    for index, key in enumerate(KEYS, 1):
        issue = issues_by_key.get(key)
        fields = issue.get("fields", {}) if issue else {}
        status = ((fields.get("status") or {}).get("name") or "")
        if status == "Cancelled":
            removed.append(key)
            continue
        assignee = fields.get("assignee") or {}
        rows.append({
            "No": len(rows) + 1,
            "Key": key,
            "Summary": fields.get("summary", "") if issue else "(fetch failed)",
            "Status": status,
            "Type": ((fields.get("issuetype") or {}).get("name") or ""),
            "Assignee": assignee.get("displayName") or "unassigned",
            "Components": ", ".join(c.get("name", "") for c in (fields.get("components") or [])),
            "Attachments": len(fields.get("attachment") or []),
            "Description chars": len(fields.get("description") or ""),
            "Batch": batch_label(key),
        })

    csv_path = Path("jira_prd_updated_80.csv")
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    trs = []
    for row in rows:
        cells = "".join(f"<td>{html.escape(str(row[h]))}</td>" for h in row)
        trs.append(f"<tr>{cells}</tr>")

    headers = "".join(f"<th>{html.escape(h)}</th>" for h in rows[0])
    html_path = Path("jira_prd_updated_80.html")
    html_path.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Active Jira PRD Description Updates</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 32px; color: #172b4d; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ border: 1px solid #dfe1e6; padding: 8px; vertical-align: top; }}
th {{ background: #f4f5f7; text-align: left; position: sticky; top: 0; }}
tr:nth-child(even) {{ background: #fafbfc; }}
.meta {{ color: #5e6c84; }}
</style>
</head>
<body>
<h1>Active Jira PRD Description Updates</h1>
<p class="meta">Unified list of PRD cleanup tickets excluding tickets currently marked Cancelled in Jira.</p>
<table>
<thead><tr>{headers}</tr></thead>
<tbody>
{chr(10).join(trs)}
</tbody>
</table>
</body>
</html>
""",
        encoding="utf-8",
    )
    print(f"COUNT {len(rows)}")
    print(f"REMOVED_CANCELLED {', '.join(removed) if removed else '(none)'}")
    print(f"HTML {html_path.resolve()}")
    print(f"CSV {csv_path.resolve()}")


if __name__ == "__main__":
    main()
