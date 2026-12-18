Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the full-time retention rate in postsecondary institutions for each year from 2007 through 2024?

Data Context:
- Use data collected from Title IV postsecondary institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to Fall 2010, the data include only Title IV primarily postsecondary institutions.
- For 4-year institutions, retention rate is the percentage of full-time, first-time bachelor's (or equivalent) degree-seeking undergraduates from the previous fall who are again enrolled in the current fall. For all other institutions retention rate is the percentage of full-time, first-time, degree/certificate-seeking undergraduates from the previous fall who are again enrolled in the current fall.
- Do not average institution-level percentages; aggregate the underlying counts across institutions first.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 18 lines, ordered from 2007 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <numeric percentage>}
{"year": "YYYY", "value": <numeric percentage>}
```
- year must be a four-character string in `YYYY` format.
- value must be a number (unquoted), rounded to one decimal place; trailing zeros are optional.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
