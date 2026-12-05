# Verification

`make validate` is the short check: Ruff and pytest, excluding end-to-end, soak, chaos and hardware.

Hardware playback is opt-in. It needs `HA_URL`, `HA_TOKEN`, `HA_TEST_MEDIA_PLAYER` and `SLEEPSCAPE_STREAM_BASE_URL`, and a person who wants the speaker to play. `python -m harness hardware` prints NOT_RUN and does not start audio.

The in-process player fetches the same HTTP MP3 a speaker would fetch and decodes it. A passing result means the bytes are a decodable MPEG stream. It does not mean a Nest or a Google Home accepted them.
