#!/usr/bin/env bash
# PostToolUse hook: cheap formatting + lint of the single edited Python file (never the test suite).
f=$(jq -r '.tool_input.file_path // empty')
case "$f" in
  *.py) cd "$CLAUDE_PROJECT_DIR" && uv run ruff format -q "$f" && uv run ruff check --fix -q "$f" >&2 || exit 2 ;;
esac
