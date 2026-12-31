# Kokoro Angel

Kokoro Angel reads selected or copied text aloud on Linux and shows **Angel**, an animated hologram, while it speaks. It runs a local Kokoro speech service and connects it to Hyprland shortcuts, Waybar, browser reading controls and optional Codex hooks.

![Angel rendered with her default appearance](docs/images/angel-neutral.png)

*A frame from Angel's current animation, shown on the dark reference background.*

The reader menu and Waybar controls on the original Hyprland setup:

![Kokoro reader menu in Worf](docs/images/worf-menu.png)

![Kokoro automatic speech and Angel controls in Waybar](docs/images/waybar-kokoro.png)

This setup grew out of a personal Hyprland desktop. The instructions below assume an existing Hyprland session, Waybar and PipeWire audio. The menu uses `~/.local/bin/worf` when present and otherwise looks for Wofi. The included Lua bindings use helpers from the original configuration; standard Hyprland examples are provided below.

The default runtime uses Vulkan when available, including compatible AMD, NVIDIA and Intel GPUs, and falls back to CPU. A CPU-only build is also available. Kokopop supports x86-64 and ARM64, but this project has been tested here only on x86-64 with an AMD RX 570 and CPU; other GPUs and ARM systems are unverified.

The repository reconstructs the project's development from working files. Codex assisted with implementation, documentation and portability. **The install path has not yet been verified end to end on a clean machine.**

## Install

### 1. Install dependencies

On Arch Linux, install these packages from a terminal:

```sh
sudo pacman -S --needed base-devel cmake git curl vulkan-headers shaderc glslang spirv-headers \
  python python-gobject python-cairo python-pillow python-markdown-it-py gtk3 gtk-layer-shell \
  gstreamer gst-plugins-base gst-plugins-good pipewire-pulse wl-clipboard libnotify playerctl
```

Install Wofi if you do not have Worf at `~/.local/bin/worf`. For GPU acceleration, install a Vulkan driver appropriate for your GPU; for example, AMD systems can use RADV. Other distributions need equivalent packages and a systemd user session. For a CPU-only build, the Vulkan headers, shader tools and Vulkan driver are not needed.

### 2. Download and install

Run this inside your Hyprland session:

```sh
git clone https://github.com/materialSlime/kokoro-angel.git
cd kokoro-angel
./install.sh
```

On a first install, the script builds the pinned Kokopop Vulkan runtime and downloads the model. It places application files under `~/.local/share/`, commands under `~/.local/bin/`, and user services under `~/.config/systemd/user/`. It creates a private access token, enables and starts the reader, and starts the selection watcher for the current session. It does not configure Hyprland or Waybar for you.

To build without Vulkan support, use `KOKORO_BUILD_BACKEND=cpu ./install.sh` instead. This option applies when building a new runtime; the installer reuses an existing runtime. CPU speech may be slower.

The build needs network access and can take time. `KOKORO_JOBS=2 ./install.sh` limits parallel compilation. If an incomplete runtime or model already exists, the build script asks for an empty destination; inspect the existing files before replacing them.

### 3. Add shortcuts and start Angel

For a standard `hyprland.conf`, add the following lines and reload Hyprland. Adjust the modifier or keys if they conflict with your existing shortcuts:

```ini
bind = SUPER, A, exec, ~/.local/bin/kokoro-reader toggle
bind = SUPER, D, exec, ~/.local/bin/kokoro-reader menu
bind = SUPER SHIFT, A, exec, ~/.local/bin/kokoro-switch automatic
bind = SUPER SHIFT, S, exec, ~/.local/bin/kokoro-switch avatar
exec-once = systemctl --user start kokoro-selection-watch.service kokoro-avatar.service
```

If your Hyprland configuration uses Lua helpers instead, adapt the examples in [`desktop/bindings.lua`](desktop/bindings.lua). The watcher and avatar units have no enable target, so start them at login as shown. To start Angel in the current session without logging out:

```sh
systemctl --user start kokoro-avatar.service
```

### 4. Add Waybar controls

Merge the `custom/kokoro` object from [`desktop/waybar.jsonc`](desktop/waybar.jsonc) into your Waybar configuration, and add `custom/kokoro` to your chosen `modules-left`, `modules-center` or `modules-right` list. Restart Waybar to load it. Left-click toggles automatic narration; right-click hides or shows Angel. The icon glyphs need a compatible Nerd Font.

### 5. Try it

Select text and press **Super+A**. If no fresh selection is available, the reader uses the clipboard. Press Super+A again to stop the current reading. **Super+D** opens the menu for reading the clipboard, choosing a voice, changing speed and stopping playback. A voice plays a preview before you confirm it.

For a quick check without adding shortcuts, copy text and run:

```sh
~/.local/bin/kokoro-reader read
```

**Super+Shift+A** switches automatic narration off or on; manual reading remains available. **Super+Shift+S** switches Angel's visibility independently. Media controls can pause and resume Kokoro through MPRIS, and eligible media paused by Kokoro can resume afterwards.

## Uninstall

From the checkout, run `./uninstall.sh --dry-run` to see what will be removed, then run `./uninstall.sh` in your desktop session. Settings and the access token are kept by default; use `./uninstall.sh --purge-settings` to remove them as well. Remove any Kokoro entries you added to Hyprland, Waybar, Codex and Violentmonkey separately. The checkout, backups, recordings and system packages are kept.

## Optional integrations

**Browser:** Install Violentmonkey, then create a userscript using the contents of `~/.local/share/kokoro-reader/kokoro-reader.user.js`, generated by the installer. That file contains your private service token; keep it private. Its toolbar can be hidden and restored with Alt+Shift+K.

**Obsidian:** The desktop reader cleans common Markdown and Obsidian markup when reading text from an active Obsidian window. Select text and use Super+A, or copy it and use the menu.

**Codex:** Copy the three Python files in `codex/` to `~/.codex/hooks/`, install `markdown-it-py`, and merge the following events into `~/.codex/hooks.json`. Replace `/home/user` with your actual home directory and review the installed hooks in `/hooks`. These hooks send progress and final replies to the local reader.

```json
{
  "hooks": {
    "PreToolUse": [{"hooks": [{"type": "command", "command": "/usr/bin/python3 /home/user/.codex/hooks/kokoro-progress.py", "timeout": 3}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "/usr/bin/python3 /home/user/.codex/hooks/kokoro-response.py", "timeout": 5}]}]
  }
}
```

## Angel

Angel fades in during speech and uses text cues to choose expressions. The current portrait has twelve transparent expression loops, a soft silhouette-shaped shadow, and a compact click-through overlay. The [Angel guide](avatar/README.md) explains the expressions, appearance settings, frame timing and voice comparison recordings. The frame set adds approximately 103 MB to the checkout.

## Troubleshooting

- Check the reader with `systemctl --user status kokoro-reader.service` and view errors with `journalctl --user -u kokoro-reader.service -b`.
- Check `kokoro-selection-watch.service` if selected text is stale; copied text remains available through the menu.
- Check `kokoro-avatar.service` if speech works but Angel does not appear. Angel only appears during reading when its visibility toggle is on.
- If the menu fails to open, check that `~/.local/bin/worf` exists or that `wofi` is on your PATH.
- If the runtime fails to build, check the dependency list and your Vulkan development packages. The runtime build has not been validated on a clean installation.

## How it fits together

The reader listens on `127.0.0.1:18765` and requires the token in `~/.config/kokoro-reader/token`. It loads the model on demand and releases it after ten idle minutes. The desktop commands send requests to that service; the watcher tracks selection freshness; Angel follows playback and text-based expression cues.

[`build-runtime.sh`](build-runtime.sh), written by Codex, builds a pinned [Kokopop revision](https://github.com/tterrasson/kokopop/tree/73ed5710cb37ca0384bc4bfdd7138d13605c9a88) and verifies the downloaded [Kokoro model](https://huggingface.co/tterrasson/Kokoro-GGUF) using SHA-256. Run it with a destination argument to build elsewhere; it expects that destination's `runtime` and `kokoro.gguf` paths to be absent. Set `KOKORO_BUILD_BACKEND=cpu` for a CPU-only build.

At runtime, `KOKORO_BACKEND` can be `auto` (the default), `cpu` or `vulkan`. To force one for the user service, run `systemctl --user edit kokoro-reader.service` and add, for example:

```ini
[Service]
Environment=KOKORO_BACKEND=cpu
```

Then run `systemctl --user restart kokoro-reader.service`. An explicit `vulkan` selection fails if Vulkan is unavailable; `auto` falls back to CPU.
