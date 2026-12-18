Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many full-time instructional staff are employed by degree-granting postsecondary institutions for each year from 2013 through 2024?

Data Context:
- Use data collected from Title IV degree-granting institutions in the United States (the 50 states plus DC, excluding territories).
- The data do not include full-time instructional staff from institutions that have less than 15 full-time staff.
- Full-time instructional staff from administrative offices are included.
- Data were not collected for 2014; skip that year.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 11 lines, ordered from 2013 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <number>}
{"year": "YYYY", "value": <number>}
```
- year must be a four-character string in `YYYY` format, for example "2013", "2015", "2016", ... "2024" (11 lines).
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
