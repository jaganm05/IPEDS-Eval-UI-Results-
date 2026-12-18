Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many degree-seeking undergraduate students enrolled in postsecondary institutions within 12 months of graduating high school for the first time in the fall for each year from 2004 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to Fall 2010, the data include only Title IV primarily postsecondary institutions.
- Fall enrollment by state residence of first-time undergraduate students is collected annually, but institutions are required to respond only in even-numbered years.
- Report even-numbered years only; skip odd-numbered years.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 11 lines, ordered from 2004 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <number>}
{"year": "YYYY", "value": <number>}
```
- year must be a four-character string in `YYYY` format, for example "2004", "2006", "2008", ... "2024" (11 lines).
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
