# Test Log

## A. Automated offline tests (`python tests/run_tests.py`)

| # | Test | Result |
|---|------|--------|
| 1 | Sample CSV loads (>=150 rows) | PASS |
| 2 | Missing column -> clear error | PASS |
| 3 | Empty DataFrame -> clear error | PASS |
| 4 | Header-only CSV -> clear error | PASS |
| 5 | Wrong file (a,b columns) -> error | PASS |
| 6 | EDGE: supplier with one order is scored | PASS |
| 7 | EDGE: order not yet received excluded + counted pending | PASS |
| 8 | EDGE: supplier with only pending orders is unranked | PASS |
| 9 | Weights sum to 1 | PASS |
| 10 | Hand check Supplier A (score 85.62) | PASS |
| 11 | Hand check Supplier B (score 74.13) | PASS |
| 12 | Invalid rows (rejected > ordered) skipped with note | PASS |
| 13 | Rank strictly follows coded score | PASS |
| 14 | Column names normalised (case/spaces) | PASS |
| 15 | Equal prices -> no divide-by-zero | PASS |
| 16 | Prompt contains no raw CSV rows | PASS |
| 17 | Valid AI JSON accepted | PASS |
| 18 | Invalid AI JSON rejected | PASS |
| 19 | Missing API key -> clear message | PASS |
| 20 | No hardcoded API key in code | PASS |

## B. Live Groq tests (run manually with your API key - fill in Pass/Fail)

| # | Test | Result |
|---|------|--------|
| 21 | Review notes generated for every scored supplier on the sample CSV | _not yet run_ |
| 22 | Improvement email is for the lowest-scoring supplier and uses neutral tone | _not yet run_ |
| 23 | Summary is one paragraph and quotes the correct top/bottom supplier | _not yet run_ |
| 24 | Invalid API key shows a clear UI error (no crash) | _not yet run_ |
| 25 | Single-order supplier note says conclusions are tentative | _not yet run_ |

## C. Prompt improvement (ONE change) - fill in after running

- **Change:** in `prompts/review_note.txt`, add the line "If the supplier has very few received orders, say that conclusions are tentative." (v1 -> v2)
- **Re-test:** run test 25 and the sample CSV with v1 (line removed) and v2 (line present).
- **Result:** _record honestly whether it helped (e.g. "v1: 0/1 notes mentioned low confidence; v2: 1/1")._

## D. Hand verification
See README section "Hand-verified scores" (Suppliers A and B, matched by tests 10-11).
