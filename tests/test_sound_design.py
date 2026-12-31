"""Take processing uses the supplied recording and sample rate, with no model dependency."""
import io

import numpy as np
import pytest
import soundfile as sf

from kakapo.project.artifacts import ArtifactStore, sha256_file
from kakapo.project.model import ProjectError
from kakapo.project.sound_design import Design


def recording(store, wave, rate):
    data = io.BytesIO()
    sf.write(data, wave, rate, format="WAV", subtype="PCM_24")
    return store.put_bytes(data.getvalue(), "wav", licence={"commercial_use": "no"})


@pytest.mark.parametrize("rate", [16000, 44100])
def test_filter_response_speed_and_repeatability(tmp_path, rate):
    store = ArtifactStore(tmp_path)
    t = np.arange(rate) / rate
    wave = sum(.2 * np.sin(2 * np.pi * f * t) for f in (80, 800, 4000))
    key = recording(store, wave, rate)
    assert Design().render(store, key, 1.) == key
    recipe = Design(speed=1.5, source_in_s=.25, highpass_hz=500., lowpass_hz=1800.)
    made = recipe.render(store, key, 1.)
    assert recipe.render(store, key, 1.) == made != key
    assert sha256_file(store.path(key)) == key
    assert store.record(made)["inputs"] == [key] and store.record(made)["licence"] == store.record(key)["licence"]
    take, sr = sf.read(store.path(made))
    assert sr == rate and len(take) == pytest.approx(rate * .5, abs=1)
    spectrum = np.abs(np.fft.rfft(take * np.hanning(len(take))))
    assert np.argmax(spectrum) == 600  # 800 Hz at 1.5x, measured over half a second
    assert max(spectrum[60], spectrum[3000]) < .12 * spectrum[600]


def test_drive_and_space_are_bounded_and_add_no_latency(tmp_path):
    store = ArtifactStore(tmp_path)
    wave = np.zeros(16000)
    wave[1800:1802] = [.25, .75]
    key = recording(store, wave, 16000)
    out = Design(drive=.6, space=.7).render(store, key, 1.)
    data, _ = sf.read(store.path(out))
    assert data.shape == (16000, 2) and np.max(np.abs(data)) <= 1.
    assert np.count_nonzero(data[:1800]) == 0 and np.all(data[1800] > .25)
    assert np.count_nonzero(data[1802:]) > 0 and not np.array_equal(data[:, 0], data[:, 1])


@pytest.mark.parametrize("control", [dict(space=2.), dict(drive=-.2), dict(source_in_s=15.), dict(speed=.1),
                                     dict(lowpass_hz=100., highpass_hz=150.), dict(speed=float("nan"))])
def test_recipe_bounds(control):
    with pytest.raises(ProjectError):
        Design.of(control)
