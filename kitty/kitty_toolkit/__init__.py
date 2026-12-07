"""kitty-toolkit: a small, modular terminal toolkit for kitty.

The package deliberately uses only the Python standard library and kitty's
native remote-control/graphics APIs.  Feature modules live in ``features/`` and
are imported lazily, only when their command is invoked.
"""

__version__ = "0.1.0"
