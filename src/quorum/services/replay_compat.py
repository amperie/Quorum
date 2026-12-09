"""Pinned compatibility bridges for storage-only recording changes."""
from hashlib import sha256
from pathlib import Path

from quorum.core.recording import digest_json

# Pin both sides of the reviewed change. Editing either implementation disables
# this bridge; every other execution file must still match the recorded digest.
PREVIOUS = {'core/recording.py': 'e649aa52d3607b32d938b4c7119f1cabb77271740937823b92ec36739967382b', 'services/engine_recording.py': '105d5e560c82b3f1b8fe3b8ef12c032d904849a32d55cf9398ebaf5348704dc3'}
PREVIOUS_WINDOWS = {'core/recording.py': '4109c5fe392fef45e9deebbfc4677aa9410f1afef0c66df859d84719899ab760', 'services/engine_recording.py': 'a74be982bf43cefe9408191ab61e5f6a28c4347b7d942e7b6d1959fb4182f933'}
CURRENT = {'core/recording.py': 'ccbf3c67cd37862cd3615be2031d6dc5cbab987dee6093aa653897d8e62ec541', 'services/engine_recording.py': 'ea59cdeef05e87892f5b4d0eda6d82ac04bc0f8e41673a86f31ea81df95d916f'}


def previous_layout_fingerprint(*, windows: bool = False) -> str | None:
    package = Path(__file__).resolve().parents[1]
    if any(sha256((package / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != checksum for name, checksum in CURRENT.items()):
        return None
    paths = sorted((package / "core").rglob("*.py"))
    paths += [package / name for name in ("runner.py", "bootstrap.py", "services/engine_runs.py",
        "services/engine_recording.py", "services/branching.py")]
    entries = {p.relative_to(package).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    entries.update(PREVIOUS_WINDOWS if windows else PREVIOUS)
    return digest_json(entries)


# Execution ownership/recovery changes no commands, observations, or state hashes.
RECOVERY_CURRENT = "ff7cc3c41b357e51c604693f5ab58dbd0d8ad0571102c0aea34136bdd4214593"
RECOVERY_PREVIOUS = ("66175da05885087976c5dddb0f3ec4250387b4808fddb95d155b52ec62f536d0",
                     "3ee896ddb6f2cdb6581713921342f56352a24478a1bf6bee4fb9e09b854f35c5")


def previous_recovery_fingerprints() -> set[str]:
    package = Path(__file__).resolve().parents[1]
    engine = package / "services/engine_runs.py"
    if sha256(engine.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != RECOVERY_CURRENT:
        return set()
    paths = sorted((package / "core").rglob("*.py"))
    paths += [package / name for name in ("runner.py", "bootstrap.py", "services/engine_runs.py",
              "services/engine_recording.py", "services/branching.py")]
    entries = {p.relative_to(package).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    layouts = [{}, PREVIOUS, PREVIOUS_WINDOWS] if previous_layout_fingerprint() else [{}]
    return {digest_json({**entries, **layout, "services/engine_runs.py": engine_hash})
            for engine_hash in RECOVERY_PREVIOUS for layout in layouts}


def storage_layout_compatible(recorded_hash: object) -> bool:
    previous = previous_layout_fingerprint()
    return isinstance(recorded_hash, str) and recorded_hash in ({previous, previous_layout_fingerprint(windows=True)} | previous_recovery_fingerprints())
