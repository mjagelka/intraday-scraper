#!/usr/bin/env bash
# Status line: model and session cost, so spend stays visible without typing a command.
jq -r '"\(.model.display_name // "claude") | $\((.cost.total_cost_usd // 0) | . * 100 | round / 100)"'
