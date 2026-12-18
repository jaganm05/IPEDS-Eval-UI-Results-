Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many full-time equivalent students enroll in postsecondary institutions annually for each year from 2009 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- This is the full-time equivalent enrollment at institutions from July 1 of one year through June 30 of the next.
- Prior to 2010-11, institutions could choose to report on the 12-month period between July 1 and June 30 or September 1 and August 31.
- The full-time-equivalent (FTE) enrollment displayed in this table is calculated from institutions’ instructional activity over a 12-month period.
- For institutions following a quarter calendar system, 45 undergraduate credit hours is considered one undergraduate FTE and 36 graduate credit hours is considered one graduate FTE.
- For institutions following a semester, trimester, 4-1-4, or other academic year calendar system, 30 undergraduate credit hours is considered one undergraduate FTE and 24 graduate credit hours is considered one graduate FTE.
- For all calendar systems (both academic year-based systems and continuous enrollment systems), 900 undergraduate contact hours is considered one undergraduate FTE.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 15 lines, ordered from 2009-10 through 2023-24.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <number>}
{"year": "YYYY-YY", "value": <number>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a year, for example "2009-10", "2010-11", "2011-12", ... "2023-24".
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
