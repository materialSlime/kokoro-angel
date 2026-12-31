# Angel avatar

Angel is the optional holographic portrait for Kokoro Desktop. She appears during speech and fades out when playback ends or the pointer approaches. Her expression follows approximate cues in the text, including recognized mood headings; it is not derived from the audio itself. The renderer plays the supplied transparent V12 frames at their original nine-second loop timing, with the pixel grid and glow already baked into each frame.

Complete the [main installation guide](../README.md) before starting Angel. GTK 3, GTK Layer Shell, Pycairo and Pillow are required in the graphical session.

## Start and hide Angel

Start the service in your Hyprland session:

```sh
systemctl --user start kokoro-avatar.service
```

The service displays Angel when the reader is speaking. Stop it with `systemctl --user stop kokoro-avatar.service`. For startup on each Hyprland session, add the `exec-once` line shown in the main guide; this service does not have an enable target.

After adding the example controls, **Super+Shift+S** or a right-click on the Waybar Kokoro module toggles Angel's visibility. **Super+Shift+A** or a left-click toggles automatic narration independently. Manual reading remains available when automatic narration is off.

## Expressions

The frame set contains Neutral, Happy, Excited, Sad, Angry, Fearful, Surprised, Confused, Thinking, Concerned, Talking and Sleepy. The reader uses simple text cues, not audio analysis or a language model. Ordinary narration normally returns to Neutral instead of carrying a smile from the previous passage. Some existing cues use the nearest available loop: curiosity uses Thinking, playfulness uses Excited, and tender or longing cues use Neutral. Text classification is approximate, so context or negation can still be misread.

To choose expressions explicitly, put a recognized heading on its own line in the text being read:

```text
[Happy]
I am delighted to see you.
[Concerned]
I hope you are all right.
[Neutral]
Let us continue.
```

The reader uses each recognized heading for the following text until the next recognized heading; it does not speak the heading. The twelve names above work as headings, as do the combined cues such as `[Joy & Excitement]` and `[Dread & Anxiety]`.

## Appearance and frames

The active images are the original transparent 720×720 V12 frames in `frames-final/`. The portrait displays at 360×360 with nearest-neighbor scaling to keep the grid sharp. Each expression contains 44 frames, played at 44/9 frames per second. A soft dark shadow follows the portrait's silhouette and fades into the desktop. The overlay uses the saved opacity, background dimming, fade, expression transition and pointer avoidance settings in `~/.config/kokoro-avatar/visual-settings.json`. The earlier color, grid and hexagon controls do not alter these already-rendered frames.

![Angel with a happy expression](../docs/images/angel-happy.png)

*Rendered preview of Angel's happy expression.*

The PNGs already contain the glow and grid; they are drawn with transparency rather than being processed through the previous portrait effects. The renderer samples the sequence at `floor(time × 44 / 9) % 44`, caches recently used frames, and crossfades when the requested expression changes. The dark shadow is derived from each frame's transparency, expanded and blurred behind her; it is not part of the source image. Pointer avoidance and the fade are applied to the complete overlay.

To adjust the active settings, edit the JSON object at `~/.config/kokoro-avatar/visual-settings.json`. A new installation uses the defaults from `visual_settings.py` until overrides are saved. For example, add or change these keys in the existing object:

```json
{
  "overall_opacity": 0.95,
  "dim_strength": 0.5,
  "dim_softness": 0.4,
  "expression_time": 0.55,
  "fade_time": 0.15,
  "pointer_margin": 170
}
```

Opacity and dim strength control the overlay and its shadow; dim softness controls the shadow's falloff. Transition and fade times are in seconds, and pointer margin is in pixels. Use valid JSON and retain any other settings you want to keep. Invalid settings cause Angel to use the defaults. The settings module defines the permitted ranges.

The repository includes only the ready-to-use transparent frames from the V12 package; the source videos, separate glow layers and generation data are not needed at runtime. The frame set is about 103 MB. `install.sh` copies it to `~/.local/share/kokoro-avatar/frames-final/`.

## Record comparisons

Install FFmpeg alongside the avatar dependencies, then run:

```sh
~/.local/share/kokoro-avatar/record-comparison.py
```

The script generates separate MP4 files in a timestamped folder under `~/Videos/Angel/`. It renders the current portrait with Bella, and separate voice comparisons with Heart, Bella, Emma and Isabella. Each uses the same demonstration text. The videos are rendered from avatar images on a plain background, with locally generated speech; they do not record the desktop, wallpaper or microphone.

Use `--output-dir /path/to/folder` to choose a location and `--fps 30` to change the frame rate. To record the current portrait with Nicole:

```sh
~/.local/share/kokoro-avatar/record-comparison.py --visuals-only --visual-voice af_nicole
```

If Angel does not appear, check `systemctl --user status kokoro-avatar.service` and `journalctl --user -u kokoro-avatar.service -b`. Confirm that speech is playing and Angel is enabled using the visibility toggle.
