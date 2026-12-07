# ig-autopilot

Scheduled Instagram Reels pipeline running on GitHub Actions:
topic rotation, text generation, voiceover (Kokoro TTS), generated animated backgrounds,
video rendering and publishing via the Instagram Graph API.
A dry-run mode renders everything without posting.

Setup: Python 3.12, `pip install -r requirements.txt`, `python -m autopilot.run --dry-run`.
Secrets are provided as GitHub Actions secrets, never stored in the repo.
Two token types are supported, chosen automatically by the client (`IG_API_HOST` overrides the host).
An Instagram Login token (starts with `IG`, long-lived for 60 days) uses `graph.instagram.com` and is renewed externally via
`refresh_access_token` (`grant_type=ig_refresh_token`), ideally weekly; the new value is then set as the `IG_TOKEN` secret.
A system user access token (starts with `EAA`, from "API setup with Unified login" / Facebook Login for Business) never expires,
uses `graph.facebook.com/v27.0` and needs no renewal; `--token-check` then queries `/{IG_USER_ID}?fields=id,username`.
Licenses of fonts, models and music: see [LIZENZEN.md](LIZENZEN.md).

## Autonomous operation

Everything runs in GitHub Actions, no local machine needed:

- `post.yml`: publishes reels three times a day.
- `insights.yml` (daily, `--insights`): collects media insights (posts 2 to 21 days old) and account insights into `log/insights.jsonl`.
- Performance-based rotation: once every style, voice and hook type has at least `optimierung.min_posts` posts with insights, the variant with the highest median of `optimierung.kennzahl` is picked with probability `optimierung.ausnutzen`; otherwise the old cycle continues so nothing is dropped. Seeded by date and slot, so it is reproducible.
- `themen.yml` (weekly, `--themen-auffuellen`): when fewer than `themen.min_vorrat` unused topics remain, Claude with the server-side web search tool proposes new ones. Candidates are validated (schema, duplicates, banned words, reachable https source) before `themen.json` is committed. Requires `ANTHROPIC_API_KEY`.
