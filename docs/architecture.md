# Architecture

One process owns the catalog, the mixers and the admin API. A second listener, started on the first play, only serves `GET /stream/{token}/audio.mp3`. The response is HTTP/1.0 with a raw body. Chunked HTTP/1.1 leaves Cast buffering without sound.

Each playing room has its own mixer, its own FFmpeg and its own token. PCM is float32, 44100 Hz, stereo, 1024-frame blocks. FFmpeg reads s16le from a pipe. The flags `-fflags nobuffer -probesize 32 -analyzeduration 0` are required before `-i`. Without them FFmpeg waits for the end of the pipe and the stream stays empty. Clients read MP3 frames from a ring so a late join starts on a frame boundary.

Gain changes retarget a one-pole smoother of about three seconds, and a source brought in while playing rises from silence. They do not restart FFmpeg. Play and stop use a four-second raised-cosine fade, so the level leaves silence and arrives without a corner. Bitrate, channel count and codec changes replace the encoder and keep the master slider.

Cast receives `media_player.play_media` with `media_content_type: audio/mp3` and `extra.stream_type: LIVE`. The URL must be an HTTP address on the LAN. The receiver reports playing and then buffering on an endless MP3. That first playing report has no audio, so the client waits for buffering and sends `media_play`. Cast then starts with the audio it already fetched. The Home Assistant client posts to `{base}/services/media_player/play_media`. For the add-on, `base` is `http://supervisor/core/api`.

Factory playback reads a bundled 16-bit WAV loop and crossfades about one second at the seam. A WAV already at 44100 Hz stereo is loaded without FFmpeg. The stream to the speaker stays MP3. Twelve of those loops are third-party recordings and keep their own licenses. The others are pre-rendered from the factory recipes, so the playing process does not synthesize them. If a loop file is missing, that source falls back to the live recipe. Grey noise is white noise shaped by the inverse of IEC 61672-1 A-weighting, normalized at 1 kHz. It is not ISO 226. Slow beds drift with smoothed noise. Rates at or above 2 Hz stay sinusoidal, so a fan still pulses. Drops, thunder and knocks are short resonators with a random pitch and pan. Surf rises, breaks and washes. A place can add a short synthesized room. Credits for the recordings are in `docs/ATTRIBUTIONS.md` and in `sleepscape/catalog/clips/NOTICE`.

The default caps are 4 playing rooms and 16 active sources. Stored rooms can exceed 4. Playback does not resume after a restart unless `resume_on_start` is set.
