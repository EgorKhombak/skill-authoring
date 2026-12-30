# Skill Authoring

Skill Authoring gives OpenCode and Codex a workflow for creating, editing, reviewing, and importing [Agent Skills](https://agentskills.io/specification). Use it to turn a repeatable process into a `SKILL.md` bundle, tighten an existing bundle without changing its behavior, or get a read-only review before publishing it.

## What it can do

- Create a skill with a clear entry point, supporting files loaded on demand, and checkable completion criteria.
- Edit an existing skill, find duplicated rules, and trace how a change affects other skills or agents.
- Build a skill with its own API CLI. The bundle includes OpenAPI extraction, Python templates, and guidance for commands, authentication, and tests.
- Review a bundle without editing it, or import a third-party skill as-is and verify the copy.

## Agents and workflow

| Role | OpenCode | Codex |
| --- | --- | --- |
| Orchestrator | Select `skill-authoring` as the primary agent. | Invoke `$skill-authoring` in the main chat. |
| Implementer | `skill-authoring-implementer` | `skill-authoring-implementer` |
| Independent reviewer | `skill-review-gate` | `skill-review-gate` |

1. **L0 Plan.** The orchestrator chooses a route, traces affected files and consumers, and records whether independent review is required. It asks for plan approval before writing.
2. **L1 Implement.** The implementer works from a scoped brief. In check mode it inspects the target read-only.
3. **L2 Verify.** The implementer runs the checks for the route, such as skill lint, link validation, and applicable tests. It returns the actual results and diff.
4. **L3 Independent Review.** When required, a fresh reviewer checks the revision and its evidence. New skills, standard check-only reviews, and changes that affect behavior require L3. As-is third-party imports use copy verification and basic checks by default, with L3 on request.
5. **Report.** The orchestrator resolves the findings and reports the Review Gate status. Completion requires `PASS` or a justified `SKIPPED`.

OpenCode's agent permissions restrict edits, shell access, and delegation by role. On Codex, the main session and its subagents use the parent session's permissions. The reviewer follows read-only instructions. [Codex subagent configuration](https://learn.chatgpt.com/docs/agent-configuration/subagents)

## Install

The installer needs Python 3.10 or newer. Use OpenCode 2.x or a recent Codex release with custom subagents enabled. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) to run the bundled lint and OpenAPI helpers. `uv` can provision their required Python versions.

```bash
git clone https://github.com/EgorKhombak/skill-authoring.git
cd skill-authoring
python3 install.py both
```

Replace `both` with `opencode` or `codex` for a single client. To install for one project, pass its existing root directory.

```bash
python3 install.py both --project /path/to/project
```

| Client | Scope | Skill directory | Agent directory |
| --- | --- | --- | --- |
| Codex | User | `~/.agents/skills/skill-authoring/` | `${CODEX_HOME:-$HOME/.codex}/agents/` |
| Codex | Project | `<project>/.agents/skills/skill-authoring/` | `<project>/.codex/agents/` |
| OpenCode | User | `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/skills/skill-authoring/` | `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/agents/` |
| OpenCode | Project | `<project>/.opencode/skills/skill-authoring/` | `<project>/.opencode/agents/` |

The installer copies the bundle and the selected clients' agent definitions to their own directories. It reuses identical copies and reports conflicts before installing. To update, check out the new revision, move any conflicting copies to a backup directory outside the clients' discovery paths, and rerun the installer. To uninstall, remove the skill directory and the installed agent files shown by the installer for the client you want to remove.

Start a new session after installing. For OpenCode's background service, run `opencode reload` if agent changes have yet to appear. For a project install, open the client in that project and trust the project in Codex if prompted. [OpenCode agent discovery](https://opencode.ai/docs/agents/) · [Codex skill discovery](https://learn.chatgpt.com/docs/build-skills)

### Install just the skill

`skills` can install the portable bundle for Codex and OpenCode. Run this in the target project, or add `-g` to install for your user. This route installs the skill. Use `install.py` to add the dedicated agents.

```bash
npx skills add EgorKhombak/skill-authoring --skill skill-authoring -a codex opencode
```

To use the standalone skill, mention `@skill-authoring` in your current OpenCode chat or invoke `$skill-authoring` in Codex. The standalone workflow uses the current agent and requires a fresh reviewer whenever the selected route calls for independent review. [OpenCode skill invocation](https://opencode.ai/docs/skills/#loading) · [Codex skill invocation](https://learn.chatgpt.com/docs/build-skills)

For a manual install, copy the entire [skill directory](skills/skill-authoring/) to one of the locations above. Copy the files from [`agents/`](agents/) for OpenCode or [`agents/codex/`](agents/codex/) for Codex into the corresponding agents directory. [Skills CLI](https://github.com/vercel-labs/skills)

## Use

In OpenCode, switch to the `skill-authoring` primary agent and describe your task.

```text
Review ./skills/release-notes/SKILL.md in read-only mode. Check its routes,
references, and completion criteria, and report the Review Gate outcome.
```

In Codex, invoke the skill in the main chat.

```text
$skill-authoring Create a skill for preparing release notes. Propose a file plan
first, then use the implementer and an independent reviewer after approval.
```

## Distribution

A public Git repository can ship the Agent Skills directory alongside client-specific agents. A Git tag gives users a fixed revision to clone. `skills.sh` is a discovery directory whose `skills` CLI installs from Git repositories. Codex also offers plugins as a native distribution channel for reusable skills. [Agent Skills specification](https://agentskills.io/specification) · [Skills directory](https://skills.sh/) · [Codex plugin documentation](https://learn.chatgpt.com/docs/build-skills#distribute-skills-with-plugins)

## License

[MIT](LICENSE)
