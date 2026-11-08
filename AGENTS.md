# Project Rules

These rules apply to the entire repository.

## Commits

- Do not add `Co-authored-by` trailers to commit messages.
- Keep commit messages concise and describe the completed change.

## Planning and Approval

- Before implementing any large feature or module, write a concrete implementation plan and present it to the user.
- Do not begin implementation until the user explicitly approves that plan.
- Treat work as large when it introduces a new subsystem, spans multiple major components, changes architecture or data flow, adds substantial dependencies, or carries meaningful operational risk.
- Small, isolated changes may be implemented without a prior approval step.

## Testing and Definition of Done

- Every feature or module, whether small or large, must include an automated test script that exercises the completed behavior.
- Store test scripts in `scripts/` or the project's established test location, and make their purpose and invocation clear.
- Run the relevant test script after implementation.
- A feature or module is not complete until its test script passes.

