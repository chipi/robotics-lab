# CLAUDE.md — robotics-lab

The repo's rules live in [`AGENTS.md`](AGENTS.md), the harness-agnostic file; Claude Code imports
it here so every harness reads the same rules.

@AGENTS.md

## Claude Code specifics

- Read the core model in AGENTS.md before designing anything that crosses a seam. If a design needs
  a test, a script or a runner to assemble a robot's stack itself, stop: that is a gap in the core
  path, to be raised with the operator, not worked around.
- Skills for this repo are in `.claude/skills/`; load the matching one before running a simulator,
  a challenge batch or a training request.
- Advisor reviews use the `advisor` agent with its own model (Fable 5.1, set in its definition); do
  not pass a `model` override.
