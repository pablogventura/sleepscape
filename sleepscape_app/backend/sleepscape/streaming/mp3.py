"""Parse MPEG audio frames so listeners can join on a valid boundary."""

# MPEG1 layer 3 bitrate index, kbps. Index 0 and 15 are invalid.
_BITRATE_MPEG1_L3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
_SAMPLERATE_MPEG1 = [44100, 48000, 32000]


def frame_length(header: bytes) -> int | None:
    """Return the full frame size in bytes, or None if the header is not MPEG1 layer 3."""
    if len(header) < 4 or header[0] != 0xFF or header[1] & 0xE0 != 0xE0:
        return None
    version = (header[1] >> 3) & 0x03
    layer = (header[1] >> 1) & 0x03
    bitrate_index = (header[2] >> 4) & 0x0F
    samplerate_index = (header[2] >> 2) & 0x03
    padding = (header[2] >> 1) & 0x01
    if version != 0b11 or layer != 0b01:
        return None
    if samplerate_index == 0b11 or bitrate_index in (0, 0x0F):
        return None
    bitrate = _BITRATE_MPEG1_L3[bitrate_index] * 1000
    sample_rate = _SAMPLERATE_MPEG1[samplerate_index]
    return int(144 * bitrate / sample_rate) + padding


class FrameParser:
    """Accumulate encoder bytes and emit only complete frames."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        self._buffer.extend(data)
        self._drop_id3()
        frames: list[bytes] = []
        while True:
            start = self._find_sync()
            if start is None:
                if len(self._buffer) > 4:
                    del self._buffer[:-3]
                break
            if start:
                del self._buffer[:start]
            if len(self._buffer) < 4:
                break
            size = frame_length(bytes(self._buffer[:4]))
            if size is None or size < 4:
                del self._buffer[0]
                continue
            if len(self._buffer) < size:
                break
            frames.append(bytes(self._buffer[:size]))
            del self._buffer[:size]
        return frames

    def _drop_id3(self) -> None:
        if len(self._buffer) < 10 or not self._buffer.startswith(b"ID3"):
            return
        size = 0
        for byte in self._buffer[6:10]:
            size = (size << 7) | (byte & 0x7F)
        total = 10 + size
        if len(self._buffer) < total:
            return
        del self._buffer[:total]

    def _find_sync(self) -> int | None:
        data = self._buffer
        limit = len(data) - 1
        for index in range(max(0, limit)):
            if data[index] == 0xFF and data[index + 1] & 0xE0 == 0xE0:
                return index
        return None
