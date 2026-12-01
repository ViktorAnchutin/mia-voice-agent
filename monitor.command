#!/bin/zsh -l
cd "$(dirname "$0")" && uv run monitor.py "$@"
