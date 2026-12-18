Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the graduation rate within 150% of normal time for bachelor’s or equivalent degree-seeking undergraduate students who received a bachelor’s or equivalent degree at 4-year postsecondary institutions for each cohort year from 1996 through 2018?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to cohort year 2004, the data include only Title IV primarily postsecondary institutions.
- For 4-year institutions, 150% of normal time is equivalent to taking 6 years to complete the bachelor’s degree or equivalent.
- Do not average institution-level percentages; aggregate the underlying counts across institutions first.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 23 lines, ordered from 1996 through 2018.
- Include each cohort year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <numeric percentage>}
{"year": "YYYY", "value": <numeric percentage>}
```
- year must be a four-character string in `YYYY` format.
- value must be a number (unquoted), rounded to one decimal place; trailing zeros are optional.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
