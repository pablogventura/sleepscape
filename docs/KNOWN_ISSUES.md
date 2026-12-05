# Known issues

- A simulated player decoding MP3 with FFmpeg is not a Cast device and not Home Assistant OS.
- After Cast starts, slider and stop changes wait on audio it already buffered. On Oficina Pablo that wait stayed about 3 s. Pausing the stream so the buffer can empty makes the speaker fill it again.
- armv7 and armhf are not built.
- Zip import checks the archive and lists names. It does not copy the audio into the library.
- dBFS is not dBA. The limiter does not know the gain of the speaker or the room.
- The custom integration is written for Home Assistant 2026.9 or newer (`probatio`). It is not executed inside Home Assistant in the default test run.
