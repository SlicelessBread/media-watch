import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "media-watch" / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    clip = d / "clip.mp4"
    _ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=10",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
        "-shortest", "-pix_fmt", "yuv420p", str(clip))
    silent = d / "silent.mp4"
    _ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=6",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "6",
        "-shortest", "-pix_fmt", "yuv420p", str(silent))
    tone = d / "tone.ogg"
    _ff("-f", "lavfi", "-i", "sine=frequency=300:duration=4", "-c:a", "libvorbis", str(tone))
    spaced = d / "my clip with spaces.mp4"
    spaced.write_bytes(clip.read_bytes())
    return {"clip": clip, "silent": silent, "tone": tone, "spaced": spaced, "dir": d}
