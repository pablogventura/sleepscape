"""Objective checks for the noise generators and the mixer."""

import numpy as np
import pytest
from scipy.signal import welch

from sleepscape.audio.constants import SAMPLE_RATE, slider_to_gain
from sleepscape.audio.dynamics import OnePole
from sleepscape.audio.layers import Tone, build_layers
from sleepscape.audio.mixer import Mixer, MixerChannel
from sleepscape.audio.spectral import SpectralNoise
from sleepscape.audio.weighting import a_weighting_db

pytestmark = pytest.mark.dsp

EXPECTED_DB_PER_OCTAVE = {
    "white": 0.0,
    "pink": -10.0 * np.log10(2.0),
    "brown": -20.0 * np.log10(2.0),
    "blue": 10.0 * np.log10(2.0),
    "violet": 20.0 * np.log10(2.0),
}


def _slope_db_per_octave(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> float:
    frequencies, power = welch(samples, fs=sample_rate, nperseg=8192)
    band = (frequencies >= 200.0) & (frequencies <= 8000.0)
    slope_per_decade, _intercept = np.polyfit(np.log10(frequencies[band]), 10.0 * np.log10(power[band]), 1)
    return float(slope_per_decade * np.log10(2.0))


@pytest.mark.parametrize("color", ["white", "pink", "brown", "blue", "violet"])
@pytest.mark.parametrize("seed", [1, 2, 7])
def test_noise_spectral_slope(color: str, seed: int) -> None:
    noise = SpectralNoise(color, seed=seed)
    audio = noise.render(SAMPLE_RATE * 8)
    slope = _slope_db_per_octave(audio[:, 0])
    assert abs(slope - EXPECTED_DB_PER_OCTAVE[color]) < 0.75


def test_grey_noise_follows_inverse_a_weighting() -> None:
    noise = SpectralNoise("grey", seed=4)
    audio = noise.render(SAMPLE_RATE * 8)
    frequencies, power = welch(audio[:, 0], fs=SAMPLE_RATE, nperseg=8192)
    level_200 = float(np.interp(200.0, frequencies, 10.0 * np.log10(power)))
    level_1000 = float(np.interp(1000.0, frequencies, 10.0 * np.log10(power)))
    expected = float(-(a_weighting_db(np.array([200.0]))[0] - a_weighting_db(np.array([1000.0]))[0]))
    assert abs((level_200 - level_1000) - expected) < 3.0


def test_segmented_render_matches_one_block() -> None:
    whole = SpectralNoise("brown", seed=11).render(8192)
    pieces = SpectralNoise("brown", seed=11)
    parts = [pieces.render(1024) for _ in range(8)]
    assert np.allclose(whole, np.concatenate(parts), atol=1e-6)


def test_brown_noise_does_not_run_away() -> None:
    audio = SpectralNoise("brown", seed=3).render(SAMPLE_RATE * 20)
    first = audio[: SAMPLE_RATE * 10]
    second = audio[SAMPLE_RATE * 10 :]
    assert np.max(np.abs(audio)) < 1.0
    assert np.isfinite(audio).all()
    rms_first = float(np.sqrt(np.mean(first * first)))
    rms_second = float(np.sqrt(np.mean(second * second)))
    assert 0.5 < rms_second / rms_first < 2.0


def test_slider_law() -> None:
    assert slider_to_gain(0.0) == 0.0
    assert slider_to_gain(1.0) == 1.0
    assert slider_to_gain(0.5) == pytest.approx(0.5**2.5)


def test_two_tones_keep_relative_gain() -> None:
    mixer = Mixer()
    low = MixerChannel("low", Tone(440.0, amplitude=1.0), slider=0.4)
    high = MixerChannel("high", Tone(1000.0, amplitude=1.0), slider=0.6)
    mixer.add(low)
    mixer.add(high)
    mixer.master_slider = 1.0
    mixer.master_smoother = OnePole(1.0)
    mixer.fade.level = 1.0
    mixer.fade.target = 1.0
    audio = np.concatenate([mixer.render(1024) for _ in range(80)])
    spectrum = np.fft.rfft(audio[-SAMPLE_RATE:, 0] * np.hanning(SAMPLE_RATE))
    freqs = np.fft.rfftfreq(SAMPLE_RATE, 1.0 / SAMPLE_RATE)
    amp_440 = abs(spectrum[np.argmin(np.abs(freqs - 440))])
    amp_1000 = abs(spectrum[np.argmin(np.abs(freqs - 1000))])
    expected = slider_to_gain(0.6) / slider_to_gain(0.4)
    assert amp_1000 / amp_440 == pytest.approx(expected, rel=0.15)


def test_gain_change_affects_only_one_tone() -> None:
    mixer = Mixer()
    low = MixerChannel("low", Tone(440.0, amplitude=1.0), slider=0.4)
    high = MixerChannel("high", Tone(1000.0, amplitude=1.0), slider=0.55)
    mixer.add(low)
    mixer.add(high)
    mixer.master_slider = 0.8
    mixer.master_smoother = OnePole(slider_to_gain(0.8))
    mixer.fade.level = 1.0
    mixer.fade.target = 1.0
    before = np.concatenate([mixer.render(1024) for _ in range(50)])
    low.slider = 0.7
    low.smoother = OnePole(slider_to_gain(0.4), seconds=0.05)
    _ = np.concatenate([mixer.render(1024) for _ in range(20)])
    after = np.concatenate([mixer.render(1024) for _ in range(50)])

    def tone_level(block: np.ndarray, frequency: float) -> float:
        size = min(SAMPLE_RATE, block.shape[0])
        window = block[-size:, 0] * np.hanning(size)
        spectrum = np.abs(np.fft.rfft(window))
        freqs = np.fft.rfftfreq(size, 1.0 / SAMPLE_RATE)
        return float(spectrum[np.argmin(np.abs(freqs - frequency))])

    assert tone_level(after, 440.0) > tone_level(before, 440.0) * 1.5
    assert tone_level(after, 1000.0) == pytest.approx(tone_level(before, 1000.0), rel=0.2)


def test_slider_move_is_still_near_the_old_level_after_one_block() -> None:
    mixer = Mixer()
    channel = MixerChannel("tone", Tone(440.0, amplitude=1.0), slider=0.8)
    mixer.add(channel)
    mixer.master_slider = 1.0
    mixer.master_smoother = OnePole(1.0)
    mixer.fade.level = 1.0
    mixer.fade.target = 1.0
    mixer.fade.done = 1
    mixer.fade.total = 1
    before = float(np.max(np.abs(mixer.render(1024))))
    channel.slider = 0.2
    after = float(np.max(np.abs(mixer.render(1024))))
    assert after > before * 0.85


def test_limiter_holds_the_ceiling() -> None:
    mixer = Mixer(ceiling_dbfs=-3.0)
    mixer.add(MixerChannel("a", Tone(440.0, amplitude=1.0), slider=1.0))
    mixer.add(MixerChannel("b", Tone(1000.0, amplitude=1.0), slider=1.0))
    mixer.master_slider = 1.0
    mixer.master_smoother = OnePole(1.0)
    mixer.fade.level = 1.0
    mixer.fade.target = 1.0
    audio = np.concatenate([mixer.render(1024) for _ in range(20)])
    ceiling = 10 ** (-3.0 / 20.0)
    assert float(np.max(np.abs(audio))) <= ceiling + 1e-4


def test_fade_in_reaches_full_level() -> None:
    mixer = Mixer()
    mixer.add(MixerChannel("tone", Tone(440.0, amplitude=0.2), slider=1.0))
    mixer.master_slider = 1.0
    mixer.master_smoother = OnePole(1.0)
    mixer.fade.start(1.0, 0.05, SAMPLE_RATE)
    audio = mixer.render(int(0.05 * SAMPLE_RATE))
    assert abs(float(audio[0, 0])) < 0.01
    assert float(np.max(np.abs(audio[-20:]))) > 0.05


def test_recipes_stay_finite() -> None:
    recipe = {
        "layers": [
            {"type": "noise", "color": "brown", "gain": 0.3, "lfo_hz": 0.1, "lfo_depth": 0.3},
            {"type": "droplets", "rate_hz": 4.0, "gain": 0.2},
            {"type": "breath", "period_s": 3.5, "gain": 0.3},
            {"type": "chirps", "rate_hz": 1.0, "gain": 0.15},
            {"type": "ticks", "timbre": "impact", "rate_hz": 1.0, "gain": 0.1, "freq": 120},
            {"type": "heartbeat", "bpm": 60, "gain": 0.2},
            {"type": "melody", "program": "lullaby", "gain": 0.15},
            {"type": "tone", "frequency": 110.0, "gain": 0.05},
            {"type": "surf", "gain": 0.2, "period_min": 5.0, "period_max": 7.0, "break_gain": 0.2},
        ],
        "space": {"mix": 0.2, "size": 0.4},
    }
    renderer = build_layers(recipe, seed=5)
    audio = np.concatenate([renderer.render(1024) for _ in range(40)])
    assert audio.shape[1] == 2
    assert np.isfinite(audio).all()
    assert float(np.max(np.abs(audio))) < 1.5


def _split_matches(recipe: dict, seed: int, frames: int, block: int) -> None:
    whole = build_layers(recipe, seed=seed).render(frames)
    pieces = build_layers(recipe, seed=seed)
    parts = [pieces.render(block) for _ in range(frames // block)]
    assert np.allclose(whole, np.concatenate(parts), atol=1e-5)


@pytest.mark.parametrize(
    "recipe",
    [
        {"layers": [{"type": "droplets", "rate_hz": 6.0, "gain": 0.2, "brightness": 0.9, "decay_ms": 40}]},
        {"layers": [{"type": "droplets", "rate_hz": 0.4, "gain": 0.3, "brightness": 0.08, "decay_ms": 500}]},
        {"layers": [{"type": "chirps", "rate_hz": 1.5, "gain": 0.2, "f_start": 1800, "f_end": 4200}]},
        {"layers": [{"type": "ticks", "timbre": "click", "rate_hz": 2.0, "freq": 2000, "gain": 0.2, "decay_ms": 12}]},
        {"layers": [{"type": "ticks", "timbre": "pulse", "rate_hz": 1.0, "freq": 4000, "gain": 0.15, "pulses": 5, "pulse_hz": 30}]},
        {"layers": [{"type": "ticks", "timbre": "croak", "rate_hz": 0.8, "freq": 240, "gain": 0.2}]},
        {"layers": [{"type": "heartbeat", "bpm": 72, "gain": 0.3}]},
        {"layers": [{"type": "surf", "gain": 0.35, "period_min": 4.0, "period_max": 6.0, "break_gain": 0.3}]},
        {"layers": [{"type": "breath", "period_s": 2.5, "gain": 0.35}]},
        {"layers": [{"type": "melody", "program": "piano", "gain": 0.2}]},
        {"layers": [{"type": "noise", "color": "pink", "gain": 0.25, "lfo_hz": 0.12, "lfo_depth": 0.6}], "space": {"mix": 0.3, "size": 0.55}},
        {"layers": [{"type": "noise", "color": "pink", "gain": 0.25, "lfo_hz": 12.0, "lfo_depth": 0.4}]},
    ],
)
@pytest.mark.parametrize("block", [300, 1024])
def test_layers_match_across_block_sizes(recipe: dict, block: int) -> None:
    frames = block * 8
    _split_matches(recipe, seed=9, frames=frames, block=block)


def test_piano_has_a_second_harmonic() -> None:
    renderer = build_layers({"layers": [{"type": "melody", "program": "piano", "gain": 0.8}]}, seed=1)
    audio = renderer.render(SAMPLE_RATE)
    window = audio[:, 0] * np.hanning(SAMPLE_RATE)
    spectrum = np.abs(np.fft.rfft(window))
    freqs = np.fft.rfftfreq(SAMPLE_RATE, 1.0 / SAMPLE_RATE)
    fundamental = float(spectrum[np.argmin(np.abs(freqs - 261.63))])
    harmonic = float(spectrum[np.argmin(np.abs(freqs - 523.25))])
    assert harmonic > fundamental * 0.05


def test_fast_lfo_stays_periodic() -> None:
    renderer = build_layers(
        {"layers": [{"type": "noise", "color": "pink", "gain": 0.5, "lfo_hz": 12.0, "lfo_depth": 0.9}]},
        seed=2,
    )
    audio = renderer.render(SAMPLE_RATE * 2)
    kernel = np.ones(180) / 180.0
    envelope = np.sqrt(np.convolve(audio[:, 0] ** 2, kernel, mode="same"))
    spectrum = np.abs(np.fft.rfft(envelope * np.hanning(envelope.size)))
    freqs = np.fft.rfftfreq(envelope.size, 1.0 / SAMPLE_RATE)
    near = spectrum[(freqs > 9.0) & (freqs < 15.0)].max()
    slow = spectrum[(freqs > 1.0) & (freqs < 4.0)].max()
    assert near > slow


def test_nan_is_removed() -> None:
    class _Bad:
        def render(self, frames: int) -> np.ndarray:
            block = np.ones((frames, 2), dtype=np.float32) * 0.1
            block[0, 0] = np.nan
            return block

    mixer = Mixer()
    mixer.add(MixerChannel("bad", _Bad(), slider=1.0))
    mixer.master_slider = 1.0
    mixer.master_smoother = OnePole(1.0)
    mixer.fade.level = 1.0
    mixer.fade.target = 1.0
    audio = mixer.render(128)
    assert np.isfinite(audio).all()
    assert mixer.nonfinite_total > 0
