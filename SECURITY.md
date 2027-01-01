# Security Policy — سياسة الأمان

## Reporting a vulnerability / الإبلاغ عن ثغرة
Please report security issues **privately** via the repository's
[Security tab](https://github.com/saweaqabdallah/FrameStudio/security)
("Report a vulnerability"), not in a public issue.
بلّغ عن الثغرات بشكل خاص من تبويب Security، مش في issue عام.

We are a small volunteer project: no bug bounty, but we will credit reporters
(with permission) and fix confirmed issues as fast as we can.

## Supported versions
| Version | Supported |
|---|---|
| Latest release (`v*`) | ✅ |
| `main` (development) | ✅ |
| Older releases | ❌ please update |

## Design promises
- **Offline-first**: editing works with no internet, no account, no telemetry.
- **No bundled keys**: optional online transcription (Gemini) uses the user's
  own key, only with explicit consent, and audio is sent only for that request.
  Never commit API keys to this repo or paste them in issues.
- **No silent execution**: optional tools (ffmpeg, whisper-cli) run only from
  the user's own `tools/` folder, for actions the user started.
- **Your files stay yours**: projects/subtitles are local files; nothing is
  uploaded by the app itself.

## Network inventory (complete)
Only these, all user-initiated: (1) Gemini transcription with the user's own
key after explicit consent — audio chunks only; (2) optional ASR model
download (size + SHA-256 shown first); (3) update check (version lookup only,
no download/install without the user). No telemetry, no analytics, no accounts.
