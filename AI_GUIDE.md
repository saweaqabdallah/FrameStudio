# FrameStudio AI Guide

FrameStudio projects are UTF-8 JSON files with the extension `.framestudio.json`. The top-level `format` is `framestudio` and `version` is an integer. Unknown fields must be preserved by tools that modify a project.

The current schema contains:

- `project.name`: display name.
- `project.resolution`: `[width, height]`.
- `project.frame_rate`: numeric frames per second.
- `media`: array of objects containing `path` and `type`.
- `timeline.video_tracks`, `timeline.audio_tracks`, and `timeline.subtitle_tracks`: reserved arrays for editing data.
- `export`: reserved object for export settings.

AI tools should return proposed structured changes for user review, never execute arbitrary code, and should preserve media paths and unknown fields.
