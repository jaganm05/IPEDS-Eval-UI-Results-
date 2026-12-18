Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the percent of undergraduate degree/certificate-seeking entering students who completed an award within 8 years at degree-granting postsecondary institutions for each cohort year from 2009 through 2017?

Data Context:
- Use data collected from Title IV degree-granting institutions in the United States (the 50 states plus DC, excluding territories).
- Do not average institution-level percentages; aggregate the underlying counts across institutions first.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 8 lines, ordered from 2009-10 through 2016-17.
- Include each cohort year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <numeric percentage>}
{"year": "YYYY-YY", "value": <numeric percentage>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a cohort year, for example "2009-10", "2010-11", "2011-12", ... "2016-17".
- value must be a number (unquoted), rounded to one decimal place; trailing zeros are optional.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
