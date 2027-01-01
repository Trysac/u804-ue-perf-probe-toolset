# Check the active render profile against the engine when a report is built

Status: accepted (generated, pending human review)

## Context

Contract C2 active-render-profile.v1 describes the render settings the editor should be running. The adapter only read the profile name, so a capture could be attributed to a profile whose settings had since been changed by hand.

## Decision

A pure core/profile.py validates the file strictly: exact keys, a 65536-byte limit and a values_sha256 recomputed from compact, key-sorted JSON of the values ordered by name. It also compares values: 1, 1.0 and true are equal, numbers compare numerically, other strings compare exactly. The adapter reads each setting once through _console_value, the only call to get_console_variable_string_value, which is not confirmed in an engine. get_report adds one 'perfil desactualizado: <setting>' warning per differing or unknown setting. compare_reports puts the same warnings in notes, because its result has no warnings field. An invalid file gives a 'perfil invalido' warning and no name, and a missing file changes nothing. A stale profile is not named in the report. An unknown setting is one for which the getter raises or returns None.

## Consequences

Reports flag a profile that no longer matches the engine. The engine getter is isolated, so a fix or a fake is a one-function change. The hash serialization is our own choice and is not validated against another tool. Older profile files without the full C2 shape now produce a warning instead of a name.
