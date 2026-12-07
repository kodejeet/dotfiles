# kitty-toolkit

A small, modular toolkit for kitty. It prefers kitty's native features
(remote control, sessions, graphics protocol, and built-in kittens) and adds
thin, lazy-loaded commands only where kitty has no native equivalent.

## Design

- **One entry point:** `kitty-tools` (symlinked into `~/.local/bin` by
  `install.sh`).
- **Lazy features:** the CLI reads small JSON sidecars at startup and imports a
  feature module only when its command is used. There are no background
  daemons, polling loops or startup network calls.
- **Optional by default:** `kitty.conf` includes `toolkit.conf`, which only
  includes `toolkit.d/*.conf`. Remove the include or disable a feature in
  `toolkit.toml` to opt out.
- **Native first:** remote files/transfer (`remote_file`, `transfer`), SSH
  (`ssh` kitten), broadcast, quick-access terminal, clipboard, notifications,
  images (`icat`) and sessions (`save_as_session`) use kitty itself.
- **Security:** every subprocess uses an argv list, never a shell. SSH hosts and
  paths are validated. Remote control stays `socket-only`. The browser bridge is
  a private Unix socket (`0700` directory, `0600` socket) reached through the
  SSH connection, never a network listener.

## Repository layout

```
bin/kitty-tools                     # wrapper; resolves the repo through its symlink
kitty/kitty_toolkit/cli.py          # command dispatch (no feature imports)
kitty/kitty_toolkit/core.py         # features/doctor/bench/install/rollback
kitty/kitty_toolkit/config.py       # TOML defaults and paths
kitty/kitty_toolkit/util.py         # safe subprocess/ssh/socket helpers
kitty/kitty_toolkit/features/*.py   # one module per feature
kitty/kitty_toolkit/features/*.json # metadata used for lazy discovery
kitty/kitty_toolkit/tests/          # stdlib unittest suite
kitty/toolkit.toml                  # user-editable configuration
kitty/toolkit.conf                  # included from kitty.conf
kitty/toolkit.d/*.conf              # per-feature keybindings
```

## Configuration

`~/.config/kitty/toolkit.toml` is loaded with stdlib `tomllib`. Missing keys
use safe defaults. Disable a feature with:

```toml
[features]
"remote-browser" = false
```

Inspect it with `kitty-tools config show`, `kitty-tools config get ssh.control_persist`,
or `kitty-tools doctor`.

## Commands

Run `kitty-tools --help` and `kitty-tools <command> --help` for the authoritative
list. Core commands:

| Command | Purpose |
| --- | --- |
| `features` | Status matrix (implementation, branch, dependencies, limits) |
| `doctor` | Kit, socket, config and dependency checks |
| `bench` | Config load, remote-control latency, idle CPU, RSS, optional startup |
| `install` | Snapshot and install/validate `toolkit.toml` |
| `uninstall` | Back up and remove the toolkit config |
| `rollback` | Restore a previous snapshot |
| `config` | Show/path/get/validate effective config |
| `version` | Toolkit, repo, commit, kitty and Python versions |

Feature commands are added by their branches (`remote`, `browser`, `ssh`,
`ports`, `image`, `session`, `agent`, `extras`). `kitty-tools features` is the
source of truth for what is merged.

## Branches and worktrees

The stable commit is tagged `stable-pre-toolkit`. Development uses one worktree
per branch under `~/gh-projs/dotfiles-worktrees/`:

- `feat/kitty-toolkit` — CLI, config, diagnostics, install/rollback (base)
- `feat/kitty-remote-files`
- `feat/kitty-remote-browser`
- `feat/kitty-ssh-persistence`
- `feat/kitty-port-discovery`
- `feat/kitty-remote-images`
- `feat/kitty-session-persistence`
- `feat/kitty-agent-integration`
- `feat/kitty-extras`
- `integration/kitty-toolkit` — only individually tested features

Feature branches are stacked on `feat/kitty-toolkit` because they share the
safe helpers; each adds disjoint files (`features/<name>.py`,
`features/<name>.json`, `toolkit.d/<name>.conf`) so they merge and revert
independently.

## Install and rollback

```sh
# from the dotfiles repo (or integration worktree)
./install.sh                 # links kitty.conf, toolkit.conf, toolkit.toml, toolkit.d
kitty-tools install          # snapshots config, writes manifest, validates
kitty-tools doctor

# rollback the toolkit config
kitty-tools rollback --list
kitty-tools rollback --to 20261207-172000

# full repository rollback (does not touch master)
git checkout stable-pre-toolkit
./install.sh
```

`install.sh` backs up non-symlink files before replacing them under
`~/.dotfiles-backup/<timestamp>/`.

## Performance policy

- No daemons, timers, polling or network requests at startup.
- Feature modules are imported on demand.
- Shell integration hooks are event-driven and run only at command completion.
- `kitty-tools bench` records config-load, remote-control, idle CPU, RSS and
  (optionally) startup time. `kitty-tools bench --startup --json` compares
  against `kitty/kitty_toolkit/baseline.json`; regressions fail with
  `--fail-on-regression`.

Baseline (2026-12-07, kitty 0.45.0, Wayland): config load ~19 ms, `kitten @ ls`
~60 ms, hidden startup ~0.85 s, idle CPU ~4.2 %, RSS ~201 MiB.
