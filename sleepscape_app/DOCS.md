# SleepScape

The add-on mixes audio inside Home Assistant and publishes one live MP3 on port 8098.

## Configuration

`announced_host` is the LAN address of this machine, not the container address and not `localhost`. Cast devices ignore mDNS. Example: `192.168.1.20`. The stream URL then looks like `http://192.168.1.20:8098/stream/<token>/audio.mp3`.

`api_token` is the bearer token for the admin API. Ingress from Home Assistant is also accepted. Leave the token empty only on a trusted local test.

`resume_on_start` starts saved rooms when the add-on boots. The default is off. A restart does not resume playback unless you turn this on.

`max_device_volume` caps the volume sent to media players. It does not measure sound pressure.

## Architectures

amd64 and aarch64. armv7 and armhf are not built.

## What this does not prove

A green test suite on a developer machine uses a simulated player. It does not prove that a Google Home, a Nest display, or Home Assistant OS accepted the stream.
