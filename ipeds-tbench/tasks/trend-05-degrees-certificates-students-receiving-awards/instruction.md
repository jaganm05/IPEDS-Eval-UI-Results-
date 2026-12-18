Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many students are awarded degrees/certificates at postsecondary institutions for each completion year from 2011 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- A student who earned multiple awards is counted once per award level.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 13 lines, ordered from 2011-12 through 2023-24.
- Include each completion year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <number>}
{"year": "YYYY-YY", "value": <number>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a completion year, for example "2011-12", "2012-13", "2013-14", ... "2023-24".
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
