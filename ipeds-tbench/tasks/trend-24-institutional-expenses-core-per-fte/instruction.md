Use only the MCP server named `us-edu-mcp` to calculate the answer -- What are the total core expenses per full-time equivalent enrollment of public and private not-for-profit postsecondary institutions for each fiscal year from 2010 through 2024?

Data Context:
- Use data from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Beginning in fiscal year 2010, expenses by functional categories under GASB and FASB reporting standards were aligned to allow comparisons of data across institutions. Public institutions reporting either GASB or FASB reporting standards or private not-for-profit institutions using FASB reporting standards are included. Core expenses are the expenses for the essential education activities of the institution. Core expenses include expenses for instruction, research, public service, academic support, student services, institutional support, scholarships and fellowships (GASB) or net grant aid to students (FASB) and other expenses. Core expenses exclude expenses for auxiliary enterprises, hospitals, and independent operations.
- Expenses from administrative offices are excluded.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 15 lines, ordered from 2010 through 2024.
- Include each fiscal year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <whole dollar amount>}
{"year": "YYYY", "value": <whole dollar amount>}
```
- year must be a four-character string in `YYYY` format.
- value must be a whole number (unquoted) in current dollars, with no `$` prefix.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
