# ig-autopilot

Scheduled Instagram Reels pipeline running on GitHub Actions:
topic rotation, text generation, voiceover (Kokoro TTS), generated animated backgrounds,
video rendering and publishing via the Instagram Graph API.
A dry-run mode renders everything without posting.

Setup: Python 3.12, `pip install -r requirements.txt`, `python -m autopilot.run --dry-run`.
Secrets are provided as GitHub Actions secrets, never stored in the repo.
The Instagram token (`IG_TOKEN`) is long-lived (valid 60 days) and is renewed externally via
`refresh_access_token` (`grant_type=ig_refresh_token`), ideally weekly; the new value is then set as the `IG_TOKEN` secret.
Licenses of fonts, models and music: see [LIZENZEN.md](LIZENZEN.md).
