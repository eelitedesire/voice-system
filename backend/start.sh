#!/bin/bash
export KMP_DUPLICATE_LIB_OK=TRUE
export PYTHONUNBUFFERED=1
source venv/bin/activate
python app_new.py
