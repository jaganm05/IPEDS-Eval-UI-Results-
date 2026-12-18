Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many students enroll in postsecondary institutions annually for each year from 2001 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to 2009-10, the data include only Title IV primarily postsecondary institutions.
- This is the unduplicated 12-month enrollment at institutions from July 1 of one year through June 30 of the next.
- Prior to 2010-11, institutions could choose to report on the 12-month period between July 1 and June 30 or September 1 and August 31.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 23 lines, ordered from 2001-02 through 2023-24.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <number>}
{"year": "YYYY-YY", "value": <number>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a year, for example "2001-02", "2002-03", "2003-04", ... "2023-24".
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
