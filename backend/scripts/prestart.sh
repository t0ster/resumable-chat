#! /usr/bin/env bash
set -e
set -x

# Create tables and seed demo data
python app/initial_data.py
