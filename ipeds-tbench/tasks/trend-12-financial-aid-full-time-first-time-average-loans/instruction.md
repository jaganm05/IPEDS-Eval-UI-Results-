Use only the MCP server named `us-edu-mcp` to calculate the answer -- What is the average amount of student loans awarded to full-time, first-time undergraduate students for each year from 2008 through 2024?

Data Context:
- Use data collected from Title IV institutions in the United States (the 50 states plus DC, excluding territories).
- Prior to 2009-10, the data include only Title IV primarily postsecondary institutions.
- Loans to students include only loans made directly to students. Federal loans to parents (Parent Loan for Undergraduate Students [PLUS]) and other loans made directly to parents are not included.
- Prior to academic year 2010-11, the data represents students receiving aid rather than students awarded aid. Students awarded loan aid are included if they accepted that aid. Students receiving aid were included if the awarded aid was disbursed.
- Important Note: Where final or revised copies exist, use them instead of provisional tables.

Write the answer to `/logs/artifacts/answer.jsonl`.

File contract:
- Write UTF-8 JSON Lines: exactly one valid JSON object per line, with no outer array.
- Include exactly 16 lines, ordered from 2008-09 through 2023-24.
- Include each year exactly once.
- Use this shape:
```
{"year": "YYYY-YY", "value": <whole dollar amount>}
{"year": "YYYY-YY", "value": <whole dollar amount>}
```
- year must be a seven-character string in `YYYY-YY` format denoting a year, for example "2008-09", "2009-10", "2010-11", ... "2023-24".
- value must be a whole number (unquoted) in current dollars, with no `$` prefix.
- Do not write Markdown, code fences, headings, commentary, or citations into the file.
