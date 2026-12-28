# Kokoro Desktop

Read copied text aloud locally on Linux. The reader runs on loopback and loads Kokoro on demand. The service releases the model after ten idle minutes.

This repository reconstructs the project from its original clipboard service and later working files. Codex assisted with implementation, documentation and portability.

## Install

Install Python 3 with PyGObject, GStreamer playback and PulseAudio plugins, markdown-it-py, wl-clipboard, libnotify and Wofi. For Angel add Pillow, Pycairo, GTK 3 and GTK Layer Shell. Run `./install.sh` in a graphical session. It builds a missing runtime, installs the files and starts the reader and selection watcher. Use `systemctl --user start kokoro-avatar.service` for Angel.

## Run from the checkout

Use Python 3, wl-clipboard, PipeWire, libnotify and a Vulkan driver. Place the Kokopop installation in `reader/runtime` and the model at `reader/kokoro.gguf`. Run these commands from the checkout.

```sh
mkdir -p ~/.config/kokoro-reader
python3 -c 'import pathlib,secrets; p=pathlib.Path.home()/".config/kokoro-reader/token"; p.touch(mode=0o600,exist_ok=False); p.write_text(secrets.token_hex(32))'
python3 reader/server.py
```

In another terminal, copy some text and run `desktop/kokoro-reader read`. Use `desktop/kokoro-reader stop` to stop.

The service accepts authenticated requests on port 18765.

Use the menu to select a voice, read the clipboard or stop. The service unit expects the reader under ~/.local/share/kokoro-reader.

The Hyprland bindings use Super+A for playback and Super+D for the menu.

The toggle now checks the Wayland primary selection before the clipboard.

The watcher checks selection freshness and the focused window. It stores hashes and timing information.

Install the userscript in Violentmonkey after replacing the token placeholder locally. Keep the generated copy private.

The Stop and PreToolUse hooks read replies and progress updates. Install markdown-it-py for Markdown support.

Angel uses GTK 3, Cairo and GTK Layer Shell to show a portrait during speech.

Expression frames respond to the text. Bracketed mood headings can guide the portrait.

The comparison script renders voice and frame combinations to separate videos using FFmpeg.

The desktop client cleans up wiki links, tasks, callouts and formatting in Obsidian.

Start kokoro-avatar-controls.service and open http://127.0.0.1:18873/ to adjust the grid, glow and background.

Set the pace for the next reading. Hide the browser toolbar and restore it with Alt+Shift+K.

Super+Shift+A toggles automatic speech. Super+Shift+S toggles Angel. Add custom/kokoro to the Waybar module list.

MPRIS handles pause, resume and stop. Kokoro resumes eligible media it paused. The menu previews voices before saving.

The reader expands common abbreviations, decimal points, URL dots and Python extensions. Codex reads visible link labels and skips code blocks.

Short sentences with a shared expression can play together. The reader prepares one clip ahead and trims quiet padding.

## Build the Vulkan runtime

Codex wrote [build-runtime.sh](build-runtime.sh) to fetch the pinned Kokopop source, build the shared libraries and verify the model with SHA-256. Install Git, CMake, a C++ compiler, curl, Vulkan development headers, glslc, glslang and SPIR-V headers. AMD users need a working Vulkan driver such as RADV.

Run `./build-runtime.sh` for the default user installation or `./build-runtime.sh /path/to/reader` to choose a different directory. Set `KOKORO_JOBS` to limit compilation parallelism. The script uses an empty destination for the runtime and model.

[Source](https://github.com/tterrasson/kokopop/tree/73ed5710cb37ca0384bc4bfdd7138d13605c9a88) · [Model](https://huggingface.co/tterrasson/Kokoro-GGUF)


## Desktop integration

Merge the examples in desktop/bindings.lua into your Hyprland configuration. They use the local bind and exec helpers. Start the watcher and avatar at login through your compositor if desired. Merge desktop/waybar.jsonc into your Waybar configuration and add custom/kokoro to a module list.

The installer generates a private script at `~/.local/share/kokoro-reader/kokoro-reader.user.js`. Paste that file into Violentmonkey. For Codex, copy the three Python files in codex/ into `~/.codex/hooks/` and merge the events below into `~/.codex/hooks.json`. Replace the paths with absolute paths for your account and review the hooks in /hooks.

```json
{
  "hooks": {
    "PreToolUse": [{"hooks": [{"type": "command", "command": "/usr/bin/python3 /home/user/.codex/hooks/kokoro-progress.py", "timeout": 3}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "/usr/bin/python3 /home/user/.codex/hooks/kokoro-response.py", "timeout": 5}]}]
  }
}
```

See [Angel's controls and recording guide](avatar/README.md) for visual settings and performance exports.
