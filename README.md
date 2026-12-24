# FrameStudio

FrameStudio is a lightweight, offline Windows video-editing application for older computers. This repository begins with the native Qt Widgets foundation: media import, basic playback, and human-readable project files.

## Current status

Version 0.1 provides:

- Native Qt Widgets desktop UI; no browser or WebView2.
- Media file import and media-list management.
- Basic playback through Qt Multimedia.
- Save/open `.framestudio.json` project files.
- Windows Release build and portable packaging workflow.

Trimming, timeline editing, subtitle editing, and FFmpeg export are planned milestones and are not claimed as complete in this version.

## Building

The supported build is Qt 5.12+ with CMake. On Windows, configure a Release build and run `windeployqt` against the resulting executable. The GitHub Actions workflow performs this packaging on a Windows runner.

## Compatibility status

Windows 7 SP1 compatibility is not yet certified. It must be tested on an actual Windows 7 SP1 installation, including media import, playback, project save/load, editing, and export once those features are implemented.
