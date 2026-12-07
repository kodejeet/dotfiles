"""Feature modules.

Each ``<name>.py`` module implements:

    add_arguments(parser)   # register subcommands/options
    run(args, config)       # return an exit code

and has a sibling ``<name>.json`` sidecar with metadata.  The CLI reads only the
sidecars at startup and imports the Python module for the selected command.
"""
