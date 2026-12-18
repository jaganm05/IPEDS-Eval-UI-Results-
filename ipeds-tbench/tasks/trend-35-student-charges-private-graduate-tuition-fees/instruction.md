Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the average amount of tuition and required fees for full-time graduate students at private postsecondary institutions operating on an academic year calendar system for each academic year from 2002 through 2025?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to 2009-10, the data include only Title IV primarily.
- Tuition and required fees are average institutional charges, not average amounts paid by students (i.e., charges are not weighted by enrollment) at postsecondary institutions.
- Tuition and fee charges for graduate students do not include charges for programs designated as doctor’s degrees—professional practice.
- Out-of-state average tuition and required fees were used for private institutions that reported varying tuitions by residency.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 23 lines, ordered from 2002-03 through 2024-25.
- Include each academic year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <whole dollar amount>}
{"year": "YYYY-YY", "value": <whole dollar amount>}
```
- year must be a seven-character string in `YYYY-YY` format denoting an academic year, for example "2002-03", "2003-04", "2004-05", ... "2024-25".
- value must be a whole number (unquoted) in current dollars, with no `$` prefix.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
