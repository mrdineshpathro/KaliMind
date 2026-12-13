# Architecture

KaliMind AI is split into small, independently testable layers. The language
model is never in the trust path for authorization.

## Request flow

```
user text
  -> Intent.parse_intent          deterministic categorization and entities
  -> Planner.plan(intent)         adapter actions, risk, verification probes
  -> Coordinator.run(plan)        per-step policy evaluation + approval
  -> CommandExecutor.execute      argv-only subprocess with limits
  -> VerificationAgent.verify     read-only postcondition probe
  -> Memory / audit / report      local persistence and traceability
```

`Agent.respond()` is the public facade. In `chat`, `suggest` and `plan` modes it
only explains; execution modes delegate to `Coordinator`. A model-generated
string can add explanation, but it cannot add steps to a plan or change a step's
risk.

## Layers

| Layer | Modules | Responsibility |
| --- | --- | --- |
| Core | `core/models.py`, `intent.py`, `planner.py`, `coordinator.py`, `executor.py`, `verifier.py`, `task_manager.py` | Data structures, deterministic planning, execution, verification |
| Security | `security/policy.py`, `validator.py`, `redaction.py`, `audit.py`, `permissions.py`, `sudo_broker.py` | Policy decisions, path/command validation, secret handling, audit trail |
| Tools | `tools/registry.py`, `tools/adapters/*.py`, `tools/discovery.py`, `tools/bootstrap.py` | Adapter contract, alias resolution, read-only discovery |
| Memory | `memory/database.py`, `learning.py`, retrieval/feedback modules | SQLite persistence, retrieval, confidence feedback |
| Inference | `inference/base.py`, `ollama_backend.py`, `llama_cpp_backend.py`, `model_manager.py`, `hardware_optimizer.py` | Backend abstraction, model discovery, selection, benchmarking |
| System | `system/hardware.py`, `system/network.py`, `system/packages.py`, `system/diagnostics.py` | Read-only probes with guarded failures |
| UI | `ui/console.py`, `ui/dashboard.py`, `ui/themes.py`, `ui/tui.py`, `banner.py` | Terminal rendering and optional Textual app |
| Configuration | `config/defaults.py`, `config/loader.py` | Safe defaults, validation, YAML/JSON persistence |

## Command specification

Every executable action is represented as `CommandSpec`:

```python
CommandSpec(
    executable="/usr/bin/apt-get",
    arguments=("install", "-y", "nmap"),
    purpose="Install nmap",
    risk=RiskLevel.HIGH,
    requires_sudo=True,
    action="install",
    tool="packages",
)
```

The executor treats `executable` and `arguments` as an argument vector. It never
joins them into a shell string. The validator rejects shell metacharacters and
control characters; the policy engine decides whether the command may run in
the current mode.

## Verification

A plan step can carry a `VerificationProbe` with a read-only command and an
optional expected output substring. The verifier runs the probe only after a
successful step; a failed probe marks the step failed. Dry runs skip probes and
report `verified=False` rather than claiming success.

## Tool discovery

`tools/discovery.py` performs read-only PATH, dpkg and man-page inspection.
Discovered executables are registered as documentation-only entries. They are
never executed merely because they were found; execution requires an adapter
with an explicit action contract.
