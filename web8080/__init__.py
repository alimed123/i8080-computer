"""Glue between the emulator and a web page (the browser demo runs it under Pyodide)."""

from .machine import WebMachine, browser_key_code, help_lines

__all__ = ["WebMachine", "browser_key_code", "help_lines"]
