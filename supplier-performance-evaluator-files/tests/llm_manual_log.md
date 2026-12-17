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
