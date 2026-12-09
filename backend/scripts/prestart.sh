#! /usr/bin/env bash
set -e
set -x

# Create app and checkpoint tables
python app/initial_data.py
