# SleepScape

SleepScape mixes colored noise and procedural scenes on the machine that runs it, encodes one MP3, and can hand that live URL to a Google Cast speaker through Home Assistant.

Closing the browser does not stop playback. The mixer, the encoder and the HTTP stream live in this process.

## Run it locally

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cd sleepscape_app/frontend && npm install && npm run build && cd ../..
.venv/bin/python -m sleepscape
```

Open `http://127.0.0.1:8099`. The admin API is on port 8099. Each session stream is `http://<lan-ip>:8098/stream/<token>/audio.mp3` with content type `audio/mpeg`.

With `SLEEPSCAPE_DEV_OPEN_AUTH=1` (the default) the admin API does not ask for a token. A Home Assistant add-on turns that off and accepts either the Ingress proxy (`172.30.32.2`) or `Authorization: Bearer <api_token>`.

## Home Assistant add-on

The add-on files are in `sleepscape_app/`. Build context is that directory:

```bash
docker build -t sleepscape:local sleepscape_app
```

Set `announced_host` to a LAN address the speaker can reach. Cast does not use `localhost` or a Docker bridge address. `armv7` and `armhf` are not built.

The physical speaker path stays unverified until you set `HA_URL`, `HA_TOKEN`, `HA_TEST_MEDIA_PLAYER` and `SLEEPSCAPE_STREAM_BASE_URL` and play on purpose. The automated suite uses an in-process player that fetches the MP3 and decodes it with FFmpeg. That is not a Cast firmware test and not a Home Assistant OS test.

## Checks

```bash
make validate
python -m harness doctor
```

`make validate` runs the linter and the short test suite. It does not install browsers, run soak loops, or touch a speaker.

## Audio

The slider follows `slider ** 2.5`. Zero is silence. The limiter ceiling is -3 dBFS. Grey noise is white noise times the inverse of IEC 61672-1 A-weighting, normalized at 1 kHz. It is not an ISO 226 equal-loudness contour. Factory scenes are procedural. They are not recordings of real places. Weather beds drift, impacts ring, and some scenes add a short synthesized room.

dBFS is not dBA. Nothing in this program measures the sound pressure at a crib. Read the calibration text in the app before using a speaker near a baby.
