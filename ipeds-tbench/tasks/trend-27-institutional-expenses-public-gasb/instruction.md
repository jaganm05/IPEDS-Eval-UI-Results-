Use only the MCP server named `us-edu-mcp` to calculate the answer -- What are the expenses (in thousands) of public postsecondary institutions using GASB standards for each fiscal year from 2010 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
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
- value must be a whole number (unquoted) in thousands of current dollars, with no `$` prefix.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
