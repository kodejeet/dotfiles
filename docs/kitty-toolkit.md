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
source of truth for what is available. The umbrella branch
`feat/kitty-toolkit` contains all eight features; see the status matrix below.

## Feature status

Every feature is lazy-loaded and independently revertible. "Native" means the
command is a thin wrapper around a kitty kitten or OpenSSH feature; "custom"
means the toolkit implements the missing piece.

| Feature | Status | Classification | Depends on | Main commands |
| --- | --- | --- | --- | --- |
| `remote-files` | implemented | native `remote_file`/`transfer` + custom SSH streaming | `ssh`, `kitten` | `remote edit/pull/push/paste-image/transfer` |
| `remote-browser` | implemented | custom Unix-socket bridge + SSH forward | `ssh`, `xdg-open` | `browser connect/bridge/open/callback/status` |
| `ssh-persistence` | implemented | native OpenSSH `ControlMaster`, `ssh-agent` + state | `ssh`, `ssh-agent`, `ssh-add` | `ssh connect/agent/forwards/status` |
| `port-discovery` | implemented | custom scan + native `ssh -O forward` | `ssh`, `fzf` (optional) | `ports scan/forward/list/close` |
| `remote-images` | implemented | native `kitten icat` + safe fetch | `kitten`, `ssh` | `image show/url/clipboard/clear` |
| `session-persistence` | implemented | native `save_as_session`/`goto_session` + tmux reattach | `kitten`, `tmux` (optional) | `session save/restore/list/show/delete/status/tmux-save/tmux-restore` |
| `agent-integration` | implemented | native `notify`/`ask` + file-based approval queue | `kitten` | `agent notify/hook/ask/request/approve/deny/pending/decision/wait/status/done/shell-init` |
| `extras` | implemented | native clipboard/themes/notify + guarded remote control | `kitten` | `extra copy/paste/theme/broadcast/notify` |

Not feasible as requested: arbitrary process persistence across a kitty
restart. Kitty restores windows, tabs, layouts and working directories, not
process memory. `session-persistence` restores layouts and can reattach live
`tmux` sessions; it does not claim to resurrect other programs.

## Feature notes

### Remote files

```sh
kitty-tools remote edit server:/etc/nginx/nginx.conf
kitty-tools remote pull server:/var/log/app.log ./app.log
kitty-tools remote push ./build.tar.gz server:/tmp/
kitty-tools remote paste-image server
```

Downloads stream through `ssh`; uploads write `<path>.kitty-tools.tmp.<pid>`
and `mv -f` it into place. A failed editor or transfer keeps the local copy and
prints its path. `transfer` delegates to kitty's native kitten when available.

### Remote browser and OAuth callbacks

```sh
# local kitty
kitty-tools browser connect server
# inside that SSH session
kitty-tools browser open https://example.com
kitty-tools browser callback 8080   # forwards remote :8080 and opens it locally
```

The local bridge listens only on a private Unix socket. The remote socket is
`/tmp/kitty-tools-browser.sock`; every request carries a random token stored in
`~/.config/kitty/browser.token` (mode `0600`). The bridge adds callback forwards
through the existing SSH control master. `--no-cleanup` keeps the token for the
next connection; by default it is removed when the session ends.

### SSH persistence

```sh
kitty-tools ssh connect server --ensure-agent --forward 8080:localhost:80
kitty-tools ssh forwards add server 5432:localhost:5432
kitty-tools ssh forwards apply server
kitty-tools ssh status server
kitty-tools ssh agent status
```

Connections use `ControlMaster=auto` + `ControlPersist` from `toolkit.toml`.
Forwards can be updated with `ssh -O forward` without reconnecting. Reconnect
attempts recreate the connection only; remote processes are not preserved.
`ssh agent ensure` creates a stable agent socket at
`~/.ssh/kitty-tools/agent.sock`; use `eval "$(kitty-tools ssh agent env)"` in a
shell.

### Port discovery

```sh
kitty-tools ports scan server
kitty-tools ports scan server --pick      # fzf, TAB selects, ENTER forwards
kitty-tools ports forward server 8080
kitty-tools ports list server
kitty-tools ports close server 8080
```

Only loopback forwards are created. Process names are shown when the remote
user is allowed to see them. `close` cancels the saved target spec, including
`--local-port` forwards.

### Remote images

```sh
kitty-tools image show shot.png
kitty-tools image show server:/tmp/shot.png
kitty-tools image clipboard
kitty-tools image url https://example.com/picture.png
kitty-tools image clear
```

Remote files are fetched through SSH and rendered with native `kitten icat`.
HTTPS downloads are restricted to `http`/`https` and a size limit
(`images.max_bytes`). Inside tmux, keep `allow-passthrough on`.

### Sessions

```sh
kitty-tools session save dev
kitty-tools session restore dev
kitty-tools session list
kitty-tools session tmux-save work
kitty-tools session tmux-restore work
```

Saves default to the XDG state directory, so daily use does not dirty the
dotfiles repo. `--tracked` saves into `~/.config/kitty/sessions`. Native
sessions restore windows, tabs, layouts and cwd. Only `tmux` processes can be
reattached, and the command says so explicitly.

### Agent integration

```sh
eval "$(kitty-tools agent shell-init)"      # opt-in bash hook
kitty-tools agent status
kitty-tools agent request --title "Allow network access?"
kitty-tools agent pending
kitty-tools agent approve ID                # also works from a phone over SSH
```

Notifications use the native `notify` kitten and work over SSH. The approval
queue is a `0700` directory of JSON files; the toolkit never executes
agent-suggested commands. The `DEBUG` trap is event-driven and only writes one
line per completed command.

### Extras

```sh
cat notes.txt | kitty-tools extra copy
kitty-tools extra paste
kitty-tools extra theme "Tokyo Night"
kitty-tools extra broadcast --match state:focused_os_window "make test"
kitty-tools extra notify "Build done"
```

`broadcast` always asks for confirmation (unless `--yes`), shows how many
windows match, and rejects backslashes and control characters so kitty's
Python-escape parsing cannot be used to inject terminal control sequences.
`theme` uses `--cache-age -1` (no network); if the local theme cache is missing,
run `kitten themes` once interactively.

## Branches and worktrees

The last pre-toolkit `master` commit is tagged `stable-pre-toolkit`.
`feat/kitty-toolkit` is the umbrella branch and contains the complete, tested
toolkit; it is the stable base for future additions and is **not** merged into
`master`. Its tip is tagged `kitty-toolkit-stable`.

Feature branches are retained for their individual history:

- `feat/kitty-remote-files`
- `feat/kitty-remote-browser`
- `feat/kitty-ssh-persistence`
- `feat/kitty-port-discovery`
- `feat/kitty-remote-images`
- `feat/kitty-session-persistence`
- `feat/kitty-agent-integration`
- `feat/kitty-extras`

`integration/kitty-toolkit` is the historical record of the tested merges and
now points at the same tree as `feat/kitty-toolkit` (plus this note).

To add a feature, branch from `feat/kitty-toolkit` and add three disjoint files:
`kitty/kitty_toolkit/features/<name>.py`, `features/<name>.json` and
`kitty/toolkit.d/<n>-<name>.conf`. The CLI discovers the JSON sidecar lazily, so
no existing module needs editing. Merging or reverting that commit adds or
removes the feature without touching the others.

## Install and rollback

```sh
# from the dotfiles repo (or integration worktree)
./install.sh                 # links kitty.conf, toolkit.conf, toolkit.toml, toolkit.d
kitty-tools install          # snapshots config, writes manifest, validates
kitty-tools doctor

# rollback the toolkit config
kitty-tools rollback --list
kitty-tools rollback --to 20261207-172000
# note: a snapshot records the state *before* a change. The very first install
# (when no toolkit.toml existed) produces an empty snapshot, so roll back to a
# later snapshot that actually contains toolkit.toml.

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

Integration re-check after merging all features: config load 18 ms, `kitten @
ls` 45-55 ms, hidden startup 858 ms, RSS 201.5 MiB — within noise of the
baseline, so no startup or idle-cost regression was accepted.

## Testing

```sh
cd ~/gh-projs/dotfiles-worktrees/integration
PYTHONPATH=kitty python3 -m unittest discover -s kitty/kitty_toolkit/tests
bin/kitty-tools features
bin/kitty-tools doctor
bin/kitty-tools bench --startup
```

Feature branches are tested before merging (85+ tests on the integration
branch). Unit tests use isolated `XDG_STATE_HOME` directories and never touch
real SSH hosts or the clipboard. Live SSH/browser tests require a configured
host and are intentionally not part of the suite.

## Security notes

- Remote control remains `allow_remote_control socket-only`; the toolkit never
  enables a TCP listener.
- SSH hosts and remote paths are validated, and every subprocess uses an argv
  list. Remote shell fragments are built only from validated paths quoted with
  `shlex`.
- The browser bridge authenticates every state-changing request with a
  `0600` token; its socket directory is `0700`.
- Port forwards bind loopback only. Non-loopback binds require an explicit
  `--allow-remote-bind`.
- `remote push`/`paste-image` are atomic on the remote side. `--ask` adds a
  confirmation for uploads; `broadcast` is always confirmed and escape-safe.
- No credentials are copied or forwarded by the toolkit.

## Rollback

Each feature is isolated in `features/<name>.py`, `features/<name>.json` and
`toolkit.d/<name>.conf`. To remove one feature:

```sh
git revert -m 1 <merge-commit>     # or delete those three files
kitty-tools features               # confirm it is gone
kitty-tools doctor
```

To remove the whole toolkit, remove `include toolkit.conf` from `kitty.conf` (or
run `kitty-tools uninstall` for the config layer) and reload kitty. State lives
under `$XDG_STATE_HOME/kitty-tools` and can be purged with
`kitty-tools uninstall --purge` or by deleting that directory.
