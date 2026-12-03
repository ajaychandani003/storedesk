
# StoreDesk – Tool Selection Evaluation

## Objective

Evaluate the agent's ability to select the correct tools for customer requests before and after integrating the calculator community tool.

## Evaluation Results

| Metric | Before Calculator | After Calculator |
|---|---:|---:|
| Total test cases | 20 | 20 |
| Passed | 18 | 20 |
| Failed | 2 | 0 |
| Accuracy | 90.00% | 100.00% |

## Accuracy Improvement

- Before integration: 90.00%
- After integration: 100.00%
- Improvement: 10 percentage points
- Failed test cases reduced from 2 to 0.

## Evaluation Method

Both evaluations used the same 20 test cases from `tests/tool_choice.jsonl`.

- **Before:** The calculator tool was not registered with the agent.
- **After:** The calculator tool was registered alongside the existing MCP tools.

The evaluation compared the actual tool names called by the agent against the expected tool names for each test case.

A test passed only when the actual and expected tool-name sets matched exactly.

## Conclusion

After integrating the calculator community tool, the agent achieved 100% tool-selection accuracy across the 20 test cases, compared with 90% before integration.

The results demonstrate improved tool selection for requests involving calculations alongside existing store operations.

## Notes

- These results measure tool-selection accuracy, not the correctness of every final response.
- The calculator package currently emits a deprecation warning and should be reviewed before production use.
