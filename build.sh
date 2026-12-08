#!/usr/bin/env bash
# Exit on error
set -o errexit
python manage.py collectstatic --noinput
python manage.py migrate
