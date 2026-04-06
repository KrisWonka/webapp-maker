#!/bin/bash
cd "$(dirname "$0")"
python3 webapp_maker.py --install
exec python3 webapp_maker.py
