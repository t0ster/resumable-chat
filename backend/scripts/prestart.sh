#! /usr/bin/env bash
set -e
set -x

# App tables (migrations), then LangGraph's checkpoint tables
alembic upgrade head
python app/initial_data.py
