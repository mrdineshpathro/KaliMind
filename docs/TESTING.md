# Testing

## Running the suite

```bash
python -m venv /tmp/venv
/tmp/venv/bin/pip install pytest pytest-asyncio PyYAML ruff mypy
/tmp/venv/bin/pytest tests
```

The suite is deliberately hermetic:

- OS-support tests write synthetic `/etc/os-release` files and point
  `KALIMIND_OS_RELEASE_PATH` at them.
- Sudo tests inject a password provider or monkeypatch `shutil.which`; no real
  privilege escalation occurs.
- Inference tests use fake backends and temporary GGUF files; no model server or
  GPU is required.
- Hardware and network probes are read-only and guarded; failures degrade to
  empty results.
- CLI integration tests run the real entry point with a temporary XDG tree.

## Layout

```
tests/unit/           pure logic: policy, validator, planner, executor, memory
tests/security/       regression tests for policy, validation and sudo safety
tests/integration/    end-to-end CLI behavior with mocked Kali metadata
tests/fixtures/       synthetic os-release file
```

## Honest status

Tests prove the mocked behavior described above. They do not prove that a real
Kali host, a real Ollama server or a real NVIDIA GPU works; those integrations
remain hardware-dependent and are documented in `KNOWN_LIMITATIONS.md`.
