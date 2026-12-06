"""8080FS, the OS's file system: a Python version and a PC tool (python -m fs8080)."""

from .filesystem import Entry, FileSystem, FileSystemError, directory_name

__all__ = ["Entry", "FileSystem", "FileSystemError", "directory_name"]
