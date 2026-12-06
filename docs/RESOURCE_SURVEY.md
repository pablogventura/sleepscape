# Resource survey

Measured on 2026-12-05. SleepScape stays off the Home Assistant OS virtual machine and runs on the same physical computer. The add-on was not installed. Home Assistant OS is not marked verified.

## Machines

The physical host is `servidor`, an Intel Celeron J1800 at 2.41 GHz, 2 cores, 7.1 GiB RAM. Home Assistant OS 18.4 runs as the `hass` virtual machine: 1 vCPU and 2 GiB, fully allocated. During the survey the host still had about 4.2 GiB available.

A Ryzen 9 5900XT (32 threads, about 3.8 GHz) was measured first, with the simulator and no speaker, to separate scenes. CPU is percent of one core, not of the whole chip.

## On the Celeron, beside the virtual machine

`python -m sleepscape` used the runtime dependencies only (no SciPy), FFmpeg 8.0.1, and a temporary data directory. The announced stream address was the host LAN address on port 8098. The only speaker used was Oficina Pablo. The other cases had no destination. The process was removed afterwards. Oficina Pablo was idle and its volume was 0.40.

| Case | Python RSS | FFmpeg RSS | Python CPU | FFmpeg CPU | Host free |
| --- | ---: | ---: | ---: | ---: | ---: |
| Idle, 3 s | 99 MiB | 0 | 0.3% | 0% | 4.2 GiB |
| Brown noise on Oficina Pablo, 12 s | 107 MiB | 50 MiB | 28% | 8% | 4.2 GiB |
| Waves with a room, no speaker, 12 s | 108 MiB | 50 MiB | 49% | 6% | 4.2 GiB |
| Waves, rough sea, and two storms, no speaker, 12 s | 110 MiB | 50 MiB | 108% | 3% | 4.2 GiB |

One room of live synthesis leaves the host load near where the virtual machine already had it (about 1.0 of 2 cores). Four heavy scenes push Python past one core and the load to about 1.6. Memory barely moves. Playback adds about 50 MiB for FFmpeg.

## Same cases from WAV loops

Measured again the same day, after factory playback read 16-bit WAV instead of synthesizing. The sample is 10 seconds of steady playback, starting 2 seconds after the session reported PLAYING. Oficina Pablo was the only speaker, then stopped. Its volume was put back to 0.40.

| Case | Python RSS | FFmpeg RSS | Python CPU | FFmpeg CPU | Host free |
| --- | ---: | ---: | ---: | ---: | ---: |
| Idle, 3 s | 100 MiB | 0 | 0% | 0% | 4.2 GiB |
| Brown noise on Oficina Pablo, 10 s | 162 MiB | 48 MiB | 19% | 7% | 4.1 GiB |
| Waves, no speaker, 10 s | 231 MiB | 48 MiB | 17% | 7% | 4.0 GiB |
| Waves, rough sea, and two storms, no speaker, 10 s | 371 MiB | 48 MiB | 22% | 7% | 3.9 GiB |

Python stays near 20% of one core for one loop or for four. The decoded WAV stays resident, so four loops use about 370 MiB in Python plus 48 MiB in FFmpeg. The host still had about 3.9 GiB free. FFmpeg did not change.

## Same scenes on the Ryzen

| Case | Python RSS | FFmpeg RSS | Python CPU | FFmpeg CPU |
| --- | ---: | ---: | ---: | ---: |
| Idle, 3 s | 106 MiB | 0 | 0% | 0% |
| One sine, 8 s | 106 MiB | 48 MiB | 2.7% | 1.0% |
| Brown noise, 8 s | 110 MiB | 48 MiB | 3.7% | 1.3% |
| Waves with a room, 30 s | 112 MiB | 48 MiB | 7.4% | 1.2% |
| Four heavy scenes, 20 s | 115 MiB | 48 MiB | 26% | 1.2% |

The room tail did not grow over 30 seconds. Brown noise costs about seven times more CPU on the J1800 than on one Ryzen core. The RSS is the same.

## Order of changes

One room beside the virtual machine fits. Do not put the process inside the 2 GiB virtual machine, and do not switch language or codec for this machine.

1. Keep SleepScape on the host, playing the WAV loops. One room is about 20% of one Celeron core plus the 7% FFmpeg already measured. Four loops stay near that, instead of filling a core.
2. The new cost is RAM for the decoded loop. One 90 second stereo loop is about 30 MiB of float PCM, and the process keeps it. Four loops were about 420 MiB with FFmpeg included, with gigabytes still free on this host.
3. Leave the speaker stream as MP3. FFmpeg is about 7% of one slow core and 48 MiB either way.
4. Skip a channel that has reached silence. The mixer still walks every enabled channel, and that copy is most of the remaining Python CPU.
