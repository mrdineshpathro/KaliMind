# Known limitations

This document is intentionally explicit about what is implemented and what is
not verified.

## Environment-dependent paths

The development host used for the current test run was Debian 12 (bookworm),
not Kali Linux. Therefore:

- Kali detection is tested against a synthetic release file; the host's own
  `/etc/os-release` is correctly rejected.
- Real `apt-get`, `systemctl`, `nvidia-smi` and sudo behavior was not exercised.
- No NVIDIA GPU was available; GPU detection returns `not detected`.
- Ollama and llama-server were not running; model discovery returns no models
  and `doctor` reports a warning.

## Hardware and model execution

- The llama.cpp backend discovers GGUF files but marks them `runnable=False`
  unless a server or reviewed loader is configured. KaliMind never downloads
  arbitrary model files.
- Benchmark numbers are produced by the local backend and are not comparable
  across machines; no benchmark figures are claimed in documentation.

## Security boundaries

- The policy engine reduces risk; it is not a sandbox. Commands still run with
  the invoking user's privileges.
- Audit logs are append-only by convention, not cryptographically tamper-proof.
- The sudo broker uses the system sudo policy; KaliMind does not replace or
  weaken it.
- The updater downloads a tagged source archive from GitHub and installs it
  with pip after explicit approval. It does not verify detached signatures or
  checksums; HTTPS and GitHub release metadata are the only provenance checks.
- `kalimind update` requires a reachable GitHub API and a writable Python
  environment. A failed install leaves the previously installed version in
  place, but pip may partially update files before reporting an error.
- Prompt-injection defenses are structural (no authority in model text), not a
  claim that every malicious string is detected.

## Optional dependencies

- `rich` is required for the colored console; a plain fallback is used when
  absent.
- `textual` is required only for `kalimind tui`; the CLI works without it.
- `numpy` is optional for the embedding backend; the hashed fallback works
  without it.
- `PyYAML` is required for YAML configuration; JSON remains supported.
