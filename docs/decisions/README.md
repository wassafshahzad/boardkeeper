# Design decisions

One short ADR per decision, written before building the part it affects.
Copy `template.md` to `NNNN-short-title.md`.

| # | Question | Status |
|---|----------|--------|
| 1 | [Which issue tracker should Boardkeeper support first, and why?](0001-board-choice.md) | Accepted |
| 2 | What counts as "stale"? A fixed number of days, or does it depend on labels or who replied last? | Open |
| 3 | Why compute numbers in code instead of letting the model do it? | Open |
| 4 | How long should an approval stay valid, and who is allowed to approve? | Open |
| 5 | How are repeated clicks, retries and crashes handled without repeating a change? | Open |
| 6 | Which AI models are supported, which is the default, and what was measured to decide? | Open |
| 7 | What happens when the AI model is slow or fails? | Open |
| 8 | Why use SQS between `receiver` and `apply`, and what happens if a message is delivered twice? | Open |
| 9 | What does one digest run cost, and how do we know? | Open |
| 10 | Which permissions does each Lambda need, and nothing more? | Open |
| 11 | What does "today" mean, and how is the top 10 ranked? | Open |
| 12 | How is untrusted issue text handled? | Open |
| 13 | [How is the core kept separate from AWS?](0013-core-separate-from-aws.md) | Accepted |
| 14 | Which open source license should Boardkeeper use? | Open |
| 15 | [Plain Strands `Agent` or `strands-harness`?](0015-plain-strands-agent.md) | Accepted |
