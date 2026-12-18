Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the percent of students enrolled in distance education courses in postsecondary institutions in the fall for each year from 2012 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Do not average institution-level percentages; aggregate the underlying counts across institutions first.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 13 lines, ordered from 2012 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <numeric percentage>}
{"year": "YYYY", "value": <numeric percentage>}
```
- year must be a four-character string in `YYYY` format.
- value must be a number (unquoted), rounded to one decimal place; trailing zeros are optional.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
