Use only the MCP server named `us-edu-mcp` to calculate the answer -- How many full-time instructional staff not in medical schools are employed by degree-granting postsecondary institutions for each year from 2002 through 2024?

Data Context:
- Use data collected from Title IV degree-granting institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to Fall 2010, the data include only Title IV degree-granting primarily postsecondary institutions.
- The data do not include medical school staff or instructional staff on less-than-9-month employment agreements/contract length.
- Instructional staff from administrative offices are not included.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 23 lines, ordered from 2002 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <number>}
{"year": "YYYY", "value": <number>}
```
- year must be a four-character string in `YYYY` format.
- value must be a whole number (unquoted).
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
