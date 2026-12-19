#!/usr/bin/env bash
export PYTHONPATH="$HOME/.local/share/shovelcheco-hub${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -m shovelcheco_hub "$@"
