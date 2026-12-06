# Next tasks

- Keep SleepScape on the physical host, not in the Home Assistant virtual machine. WAV playback of four loops stays near 30% of one Celeron core. See `docs/RESOURCE_SURVEY.md`.
- Repeat the Cast check on a second speaker. Oficina Pablo played after `media_play`; the webcam heard the tone 3.7 s after play.
- Install the add-on on Home Assistant OS (amd64 or aarch64) and confirm Ingress plus port 8098.
- Make zip import copy validated audio into `data/library` in one transaction.
- Run the browser suite when a Playwright browser is installed. `make validate` stays free of that dependency.
