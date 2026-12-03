# Repository skills

Store each reusable skill in its own subdirectory:

```text
.github/skills/
  skill-name/
    SKILL.md
```

Each `SKILL.md` should begin with YAML frontmatter containing a `name` and
`description`, followed by the instructions for the skill. Copilot-compatible
tools can discover skills placed in this directory.

## Available skills

- [incremental-implementation](./incremental-implementation/SKILL.md) — sourced
  from [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills/tree/main/skills/incremental-implementation)
  and licensed under MIT; see its [license](./incremental-implementation/LICENSE).
- [interview-me](./interview-me/SKILL.md) — sourced from
  [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills/tree/main/skills/interview-me)
  and licensed under MIT; see its [license](./interview-me/LICENSE).
- [code-review-and-quality](./code-review-and-quality/SKILL.md) — sourced from
  [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills/tree/main/skills/code-review-and-quality)
  and licensed under MIT; see its [license](./code-review-and-quality/LICENSE).
