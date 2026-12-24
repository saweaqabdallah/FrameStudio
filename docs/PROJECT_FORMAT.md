# FrameStudio Project Format

The project format is JSON encoded as UTF-8. A project must contain `format: "framestudio"` and an integer `version`. Paths may be absolute or relative to the project file; the application currently stores selected media paths as chosen by the user.

The schema will expand as timeline and subtitle editing are implemented. Consumers must preserve fields they do not understand.
