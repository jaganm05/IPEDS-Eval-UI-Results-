Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the percent of full-time, first-time students awarded financial aid for each year from 2001 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to 2009-10, the data include only Title IV primarily postsecondary institutions.
- Prior to academic year 2010-11, the data represents students receiving aid rather than students awarded aid. Students awarded loan aid are included if they accepted that aid. Students awarded grant/scholarship aid are included even if that aid was not accepted. Students receiving aid were included if the awarded aid was disbursed.
- Do not average institution-level percentages; aggregate the underlying counts across institutions first.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 23 lines, ordered from 2001-02 through 2023-24.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <numeric percentage>}
{"year": "YYYY-YY", "value": <numeric percentage>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a year, for example "2001-02", "2002-03", "2003-04", ... "2023-24".
- value must be a number (unquoted), rounded to one decimal place; trailing zeros are optional.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
