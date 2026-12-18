Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many students ages 25 and over enroll in postsecondary institutions in the fall for each year from 2003 through 2023?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to Fall 2010, the data include only Title IV primarily postsecondary institutions.
- Fall enrollment by age of student is collected annually, but institutions are required to respond only in odd-numbered years.
- Report odd-numbered years only; skip even-numbered years.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 11 lines, ordered from 2003 through 2023.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "values": [<number>, <number>]}
{"year": "YYYY", "values": [<number>, <number>]}
```
- year must be a four-character string in `YYYY` format, for example "2003", "2005", "2007", ... "2023" (11 lines).
- values must be a two-element array, ordered as: 25 and above, all ages.
- each value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
