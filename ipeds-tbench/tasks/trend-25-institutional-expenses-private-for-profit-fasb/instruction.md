Use only the MCP server named `us-edu-mcp` to calculate the answer -- What are the expenses (in thousands) of private for-profit postsecondary institutions using FASB standards for each fiscal year from 2002 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to Fiscal year 2010, the data include only Title IV primarily postsecondary institutions.
- The combined expense functional categories of (1) research and public service, and (2) academic and institutional support and student services are reported by detailed categories and are not displayed beginning with fiscal year 2014.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 23 lines, ordered from 2002 through 2024.
- Include each fiscal year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <whole dollar amount>}
{"year": "YYYY", "value": <whole dollar amount>}
```
- year must be a four-character string in `YYYY` format.
- value must be a whole number (unquoted) in thousands of current dollars, with no `$` prefix.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
