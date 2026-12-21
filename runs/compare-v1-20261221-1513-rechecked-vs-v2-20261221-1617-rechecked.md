### All screens

| Metric | V1 (before) | V2 (after) |
| --- | --- | --- |
| Screens | 42 | 42 |
| Within budget (5 s, 182 chars) | 38% | 90% |
| Correct answers (checked) | 87% | 97% |
| Within budget but wrong | 3 | 0 |
| Data questions with no tool call | 4 | 0 |
| Latency p50 | 8.84 s | 2.15 s |
| Latency p95 | 12.55 s | 3.98 s |
| Latency max | 17.00 s | 10.27 s |
| Over the time budget | 26 | 2 |
| Truncated (> 182 chars) | 0 | 2 |
| Errors | 2 | 0 |
| Model calls per screen | 1.76 | 1.24 |
| Input tokens per screen | 1125 | 900 |
| Output tokens per screen | 303 | 74 |
| Cost per 1,000 screens | $0.30 | $0.18 |

### Only the questions V2 still sends to the model (router screens left out of both columns)

| Metric | V1, same questions | V2, agent route |
| --- | --- | --- |
| Screens | 29 | 29 |
| Within budget (5 s, 182 chars) | 45% | 86% |
| Correct answers (checked) | 84% | 96% |
| Within budget but wrong | 2 | 0 |
| Data questions with no tool call | 4 | 0 |
| Latency p50 | 8.47 s | 2.66 s |
| Latency p95 | 12.77 s | 5.08 s |
| Latency max | 17.00 s | 10.27 s |
| Over the time budget | 16 | 2 |
| Truncated (> 182 chars) | 0 | 2 |
| Errors | 2 | 0 |
| Model calls per screen | 1.66 | 1.79 |
| Input tokens per screen | 1108 | 1304 |
| Output tokens per screen | 335 | 108 |
| Cost per 1,000 screens | $0.31 | $0.26 |
