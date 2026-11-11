# REA setup on this computer

REA is installed in this folder and registered with Codex. The bundled
`reverse-engineer-anything` skill is installed for Codex as well. Restart Codex
to load the new MCP connection and skill.

## Start an investigation

In Codex, point to a specific app, file, or website that you own or are allowed
to inspect. For example:

> Analyze `C:\\path\\to\\my-app.exe`. Start with a safe overview, show the
> evidence for each finding, and tell me what analysis engine is needed before
> doing any dynamic analysis.

For an extracted JavaScript or Electron application, REA can perform static
analysis without a native decompiler. You can also ask Codex to use the REA
skill to inspect a website or app and trace a behavior step by step.

## Current setup

- Codex MCP registration: configured.
- REA skill: installed (version 49).
- Node.js runtime used by REA: 24.22.1.
- Repository version checked out: see `git log -1` in this folder.
- Native analysis providers: none configured yet. Native binary decompilation
  needs a supported engine such as Ghidra, Hopper, IDA, or Kuna. Android
  analysis also needs the relevant caller-supplied tools.

## Useful local commands

Run these from this folder in PowerShell:

```powershell
node .\tools\rea-cli\node_modules\rea-agents\scripts\rea.mjs doctor
node .\tools\rea-cli\node_modules\rea-agents\scripts\rea.mjs --help
```

The repository's installation and provider guides are in `docs/installation.md`
and `docs/`.
