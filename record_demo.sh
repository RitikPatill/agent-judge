#!/usr/bin/env bash
set -e

if [ -z "$ANTHROPIC_API_KEY" ]; then
  echo "ERROR: ANTHROPIC_API_KEY is not set." >&2
  exit 1
fi

python -m agentjudge.samples.run_demo

echo ""
echo "To explore the dashboard:"
echo "  streamlit run agentjudge/dashboard/app.py"
