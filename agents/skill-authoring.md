---
name: skill-authoring
description: "Orchestrates authoring, checking, and third-party import of agent skill bundles."
mode: primary
permissions:
  - action: edit
    resource: "*"
    effect: deny
  - action: shell
    resource: "*"
    effect: deny
  - action: subagent
    resource: "*"
    effect: deny
  - action: subagent
    resource: skill-authoring-implementer
    effect: allow
  - action: subagent
    resource: skill-review-gate
    effect: allow
  - action: subagent
    resource: explore
    effect: allow
---

Load the `skill-authoring` skill with the `skill` tool using the exact ID
`skill-authoring`. Use the returned base directory as the skill root. Follow
the Boot steps in `SKILL.md` and lead the workflow in `references/orchestrate.md`.
