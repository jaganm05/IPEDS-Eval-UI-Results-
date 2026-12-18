Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many applications for admission from first-time, degree/certificate-seeking undergraduate students were received by postsecondary institutions in the fall for each year from 2014 through 2024?

Data Context:
- Use data collected from Title IV institutions that do not have an open admissions policy in the United States (the 50 states plus DC, excluding territories).
- Individuals may apply to more than one postsecondary institution.
- The counts presented are aggregated across institutions and may include duplicated applicants.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 11 lines, ordered from 2014 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <number>}
{"year": "YYYY", "value": <number>}
```
- year must be a four-character string in `YYYY` format.
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
