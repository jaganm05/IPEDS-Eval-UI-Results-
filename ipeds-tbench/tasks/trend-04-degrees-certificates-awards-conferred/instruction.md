Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many degrees/certificates are awarded at postsecondary institutions for each completion year from 2002 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to 2009-10, the data include only Title IV primarily postsecondary institutions.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 22 lines, ordered from 2002-03 through 2023-24.
- Include each completion year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <number>}
{"year": "YYYY-YY", "value": <number>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a completion year, for example "2002-03", "2003-04", "2004-05", ... "2023-24".
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
