# Configuration

Configuration is loaded from `$KALIMIND_CONFIG`, defaulting to
`~/.config/kalimind/config.yaml`. YAML requires PyYAML; JSON is accepted as a
fallback. `save_config()` writes back to the same path used for loading.

Safe defaults:

```yaml
execution:
  mode: interactive
  command_timeout: 120
  max_task_steps: 12
  max_retries: 1
  dry_run: false
  approved_directories: []
security:
  require_approval_high: true
  require_approval_medium: true
  redact_secrets: true
  audit_log: true
privacy:
  telemetry: false
  external_inference: false
  upload_system_info: false
```

Unknown settings are rejected. A small set of security-sensitive keys is
forbidden outright (`execution.shell`, `execution.allow_arbitrary_shell`,
`security.disable_policy`, `security.allow_prompt_injection`,
`privacy.telemetry_enabled`); they cannot be enabled by editing YAML.

Use `kalimind config get execution.mode` and
`kalimind config set inference.model llama3:8b` for validated updates.
