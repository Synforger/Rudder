# Setup

All steps run on the Mac that runs REAPER.

## 1. Install the tools

```bash
brew install uv mediamtx ffmpeg switchaudio-osx blackhole-2ch go-task
git clone https://github.com/Synforger/Rudder.git
cd reaper-remote
task setup
```

`task doctor` reports anything missing.

## 2. Enable REAPER's web interface

REAPER → Settings → Control/OSC/web → **Add** → *Web browser interface*.
Keep the default port 8080 (or put your port into `reaper_url`). Check it from
the Mac:

```bash
curl 'http://127.0.0.1:8080/_/TRANSPORT'
# TRANSPORT	0	0.000000	0	...
```

Leave the interface's `Username:password` field empty for now. To protect it
with a password, finish step 4 first.

## 3. Route the Mac's output through BlackHole

The live stream captures BlackHole, so whatever should be heard remotely has
to reach BlackHole.

1. Open **Audio MIDI Setup** → **+** → *Create Multi-Output Device*.
2. Tick your usual output (for example headphones) and **BlackHole 2ch**.
   Put your usual output first and use it as the clock source.
3. In REAPER → Settings → Audio → Device, choose the system default output,
   so REAPER follows whatever the Mac is set to.

The three outputs the UI switches between are:

| key | device | you hear it on |
|---|---|---|
| `headphones` | your usual output | the Mac only |
| `multi` | the Multi-Output Device | the Mac and the phone |
| `blackhole` | BlackHole 2ch | the phone only |

List the exact names with `SwitchAudioSource -a -t output` and copy them into
`config.json`.

## 4. Create `config.json`

```bash
cp config.example.json config.json
```

Fill in the device names (see [Reference](../reference/README.md) for every
key). `config.json` is git-ignored; nothing machine-specific is committed.

### A password on REAPER's web interface (optional)

REAPER's web interface listens on all interfaces, so without a password anyone
on your network can control REAPER through it.

**Set up the server first, and give REAPER the user and password after that.**
In the other order the remote stops working, because REAPER turns the server
away.

1. Create a file that only you can access, then write one `user:password` line
   into it with an editor:

   ```bash
   (umask 077 && touch ~/.reaper-web-auth)
   chmod 600 ~/.reaper-web-auth
   ```

2. Add the path to `config.json`:

   ```json
   "reaper_auth_file": "~/.reaper-web-auth"
   ```

3. Start the server, or restart it if it is already running. It reads the file
   only at start-up, and does not start when the file is missing, open to
   others or not in that form.
4. In REAPER → Settings → Control/OSC/web, edit the web interface and put the
   same `user:password` into `Username:password`.

To change the password, change the file, restart the server, then change it in
REAPER. To remove it, empty the field in REAPER first, then take the key out of
`config.json`.

## 5. (Optional) Register the REAPER scripts

Four features run REAPER actions that the repository ships as ReaScripts.
Register each one the same way:

1. REAPER → Actions → Show action list → **New action** → *Load ReaScript*,
   pick the script.
2. Right-click the new action → *Copy selected action command ID* (it starts with `_RS`).
3. Put it into `config.json` under the key below.

| script | key | what it gives the page |
|---|---|---|
| `reaper/reaper-remote-timeline.lua` | `timeline.action` | the seek bar: measures, regions, markers and the loop points; drag or tap to jump to a measure, tap a region to jump to its start |
| `reaper/reaper-remote-loop.lua` | `loop.action` | setting the loop from the seek bar: long-press a region to loop it, or long-press and slide to loop measures |
| `reaper/reaper-remote-projects.lua` and `reaper/reaper-remote-project-select.lua` | `projects.list_action` and `projects.select_action` | the project picker: the open tabs (unsaved ones marked), tap one to switch REAPER to it |
| `reaper/reaper-remote-render.lua` | `render.action` (and pick a `render.dir`) | the render button |

The timeline script only reads the project: it publishes where every measure
starts (from REAPER's tempo map, so tempo and time signature changes are
followed) and where the loop points are, and adds no undo point. The page runs
it every few seconds, so the seek bar follows edits.

The project scripts list the tabs and switch between them; nothing is saved
or closed, so no REAPER dialog can come up. A switch goes ahead only when the
chosen tab still has the name the page showed.

The loop script moves the loop points only (the play position and the time
selection stay), turns repeat on, and adds no undo point.

Register the scripts from where they will stay: an action keeps the path it
was loaded from, and while a script is missing REAPER shows an error dialog
that blocks every web request until it is closed.

The render script renders the time selection (or the whole project when there
is none) of the master mix into `render.dir`, using the project's current
render format, and restores the project's render settings afterwards.

Leave a block out to hide its feature.

## 6. Configure mediamtx

mediamtx distributes the live audio. Copy the example and point its
`runOnDemand` line and its two socket addresses at this checkout:

```bash
cp mediamtx/mediamtx.example.yml mediamtx/mediamtx.yml
# edit mediamtx/mediamtx.yml: /path/to/reaper-remote -> the absolute path of this checkout
mediamtx mediamtx/mediamtx.yml
```

Its HTTP servers listen on Unix sockets in `mediamtx/`; reaper-remote relays to
them. The publisher reaches mediamtx over RTMP on loopback, which needs FFmpeg
8.0 or later for Opus. A `mediamtx.yml` copied from an older example needs the
socket addresses, the two `authInternalUsers` entries, the `rtsp` and `rtmp`
settings and the `runOnDemand` URL of the current one. The
audio itself travels over WebRTC's UDP port 8189, which must be reachable from
the phone (on a tailnet it is, with no extra configuration). `mediamtx.yml` is
git-ignored.

## 7. Run it

```bash
task run
```

Open `http://127.0.0.1:8090/` on the Mac to check.

The first time someone listens, macOS asks whether the capturing process may
use the microphone. mediamtx starts that process (`reaper-remote publish`), so
the request is made on behalf of whatever started mediamtx: the terminal, or
the mediamtx binary when launchd starts it. Allow it: BlackHole is
an input device, and without that permission the stream is silent.

## 8. Reach it from the phone

```bash
tailscale serve --bg --set-path=/ext/reaper http://127.0.0.1:8090
```

Open `https://<your-mac>.<your-tailnet>.ts.net/ext/reaper/` (keep the trailing
slash). Serve strips the path prefix before forwarding, and the UI only uses
relative URLs, so any prefix works.

To show it in a frame of a page on another origin (another host name or port),
list that origin in `frame_ancestors` in `config.json`. Browsers show it in no
other page, so a page elsewhere cannot lay these controls under its own buttons.

## 9. (Optional) Start at login

Save as `~/Library/LaunchAgents/com.example.reaper-remote.plist`, replacing
the two paths:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.example.reaper-remote</string>
  <key>ProgramArguments</key>
  <array>
    <string>/path/to/reaper-remote/.venv/bin/reaper-remote</string>
  </array>
  <key>WorkingDirectory</key><string>/path/to/reaper-remote</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict>
</plist>
```

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.example.reaper-remote.plist
```

`PATH` must contain `ffmpeg` and `SwitchAudioSource` (or give their full paths
in `config.json`).

Run mediamtx the same way, with a second LaunchAgent whose `ProgramArguments`
are the mediamtx binary (`/opt/homebrew/bin/mediamtx`) and the absolute path
of `mediamtx/mediamtx.yml`. A server started by launchd asks for microphone access on
its own; allow it once.
