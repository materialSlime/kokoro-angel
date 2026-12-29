# Angel avatar

Angel is the optional holographic portrait for Kokoro Desktop. She appears during speech and fades out when playback ends or the pointer approaches. Her expression follows approximate cues in the text, including recognized mood headings; it is not derived from the audio itself. The renderer blends the supplied expression images, with a pixel grid, glowing edges and glass hexagons behind the portrait.

Complete the [main installation guide](../README.md) before starting Angel. GTK 3, GTK Layer Shell, Pycairo and Pillow are required in the graphical session.

## Start and hide Angel

Start the service in your Hyprland session:

```sh
systemctl --user start kokoro-avatar.service
```

The service displays Angel when the reader is speaking. Stop it with `systemctl --user stop kokoro-avatar.service`. For startup on each Hyprland session, add the `exec-once` line shown in the main guide; this service does not have an enable target.

After adding the example controls, **Super+Shift+S** or a right-click on the Waybar Kokoro module toggles Angel's visibility. **Super+Shift+A** or a left-click toggles automatic narration independently. Manual reading remains available when automatic narration is off.

## Adjust her appearance

Start the local editor:

```sh
systemctl --user start kokoro-avatar-controls.service
```

Open <http://127.0.0.1:18873/>. The controls cover the pixel grid, color, opacity, portrait fade, edge glow, hexagons, background dimming and signal effects. Choose an expression and preview background to inspect changes. The desktop avatar rebuilds its frames after slider movement stops, which can take several seconds. Settings are saved in `~/.config/kokoro-avatar/visual-settings.json`.

Stop the editor when finished:

```sh
systemctl --user stop kokoro-avatar-controls.service
```

The active images are in `frames-v5/` and `frames-v5-expanded/`, with the neutral and blink images in the avatar directory. The effects are rendered over these images; the source files are not changed when you adjust sliders.

## Record comparisons

Install FFmpeg alongside the avatar dependencies, then run:

```sh
~/.local/share/kokoro-avatar/record-comparison.py
```

The script generates separate MP4 files in a timestamped folder under `~/Videos/Angel/`. It compares the v5, v6 and v7 visual sets with Bella, and v7 with Heart, Bella, Emma and Isabella. Each uses the same demonstration text. The videos are rendered from avatar images on a plain background, with locally generated speech; they do not record the desktop, wallpaper or microphone.

Use `--output-dir /path/to/folder` to choose a location and `--fps 30` to change the frame rate. To record the three visual sets with Nicole:

```sh
~/.local/share/kokoro-avatar/record-comparison.py --visuals-only --visual-voice af_nicole
```

If Angel does not appear, check `systemctl --user status kokoro-avatar.service` and `journalctl --user -u kokoro-avatar.service -b`. Confirm that speech is playing and Angel is enabled using the visibility toggle.
