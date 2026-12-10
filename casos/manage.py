#!/usr/bin/env python3
"""Casos de Por Dentro. Uso: python3 casos/manage.py runserver"""
import os
import sys

if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'sitio.settings')
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
