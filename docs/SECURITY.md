# Security model

## Trust boundaries

The only trusted authorization decision is `PolicyEngine.evaluate()`. It runs
after approval bookkeeping and before validation and process launch. The model
produces text and structured suggestions; it has no write access to the policy
engine, the approval flag or the command vector.

## Guarantees

- **Argument-vector execution.** `CommandExecutor` calls
  `subprocess.Popen([target.executable, *target.arguments], shell=False)`.
  Shell operators are rejected by `CommandValidator` (`; | & < > $ \``).
- **No approval field on commands.** `CommandSpec` deliberately has no
  `approved` attribute. Approval is passed separately to `evaluate()` and
  `execute()`. Test `test_approval_is_not_a_command_field` enforces this.
- **Risk cannot be downgraded.** `CommandSpec.__post_init__` normalizes a string
  risk to a `RiskLevel`; metadata keys such as `approved` or `risk` are ignored
  by the policy engine.
- **Protected paths.** Write operations targeting `/`, `/etc`, `/usr`, `/boot`,
  `/dev`, `/proc`, `/sys`, `/root` and similar system paths are denied.
- **Blocked patterns.** Fork bombs, disk wipers, raw-device writes, shutdown
  family commands, `curl | sh` and destructive `rm -rf` forms are denied.
- **Kali-only runtime.** `system.hardware.detect_os()` reads
  `/etc/os-release` (or `KALIMIND_OS_RELEASE_PATH` for tests). Commands are not
  executed when the host is not Kali.
- **Password handling.** `SudoBroker` reads passwords with `getpass`, uses them
  for one invocation, never writes them to disk or audit logs, and clears
  buffers with `clear_password()`.
- **Secret redaction.** `Redactor` removes common token shapes, credential
  assignments and private-key blocks before memory or audit persistence.

## Operational cautions

- The package does not make the machine root-safe by itself; it never runs as
  root and refuses root invocations in install/uninstall scripts.
- `apt`/`dpkg`/`systemctl` adapters mark mutating actions high risk and require
  approval; an approved command is still executed as the invoking user unless
  the sudo broker is used.
- Audit logging is best-effort and append-only; it is not a tamper-proof
  ledger. Disk failure is logged, not fatal.
- Network probes are read-only diagnostics. They do not change firewall rules;
  firewall mutation actions are high risk and require approval.
- `kalimind update` is an explicit, user-approved package operation. It never
  uses sudo and never writes configuration or memory, but it does execute the
  build tooling shipped in the selected release archive.
