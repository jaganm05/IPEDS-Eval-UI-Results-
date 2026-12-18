Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the adjusted 9-month average salary of full-time instructional staff not in medical schools at Title IV degree-granting institutions for each year from 2016 through 2024?

Data Context:
- Use data collected from Title IV degree-granting institutions in the United States (the 50 states plus DC, excluding territories).
- Full-time instructional staff includes those on 9-, 10-, 11-, or 12-month contracts.
- Total salary outlays for full-time instructional staff on 10-, 11-, and 12-month contracts were adjusted to 9-month outlays by dividing the outlay for the longer contracts by their length and multiplying the result by 9.
- The “equated” outlays were then added to the outlays for 9-month staff, and the resulting sum was then divided by the total number of staff to determine an average salary.
- Salaries for staff on less-than-9-month contracts were not collected.
- Full-time instructional staff from administrative offices are included.
- Amounts displayed are in current dollars.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 9 lines, ordered from 2016 through 2024.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY", "value": <whole dollar amount>}
{"year": "YYYY", "value": <whole dollar amount>}
```
- year must be a four-character string in `YYYY` format.
- value must be a whole number (unquoted) in current dollars, with no `$` prefix.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
