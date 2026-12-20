# Project instructions

## VS Code

When adding or updating a task in `.vscode/tasks.json`, always set both `icon.id` and `icon.color`. Choose an icon that matches the task and use the color assigned to its task type below. If the task type is unclear, ask the user to identify it. If the type has no assigned color, ask the user which color to use before writing the task.

- Planning tasks use green (`terminal.ansiGreen`).
- Play and run tasks use green (`terminal.ansiGreen`).
- Debugging tasks use blue (`terminal.ansiBlue`).
- Dangerous tasks, such as destructive data operations, use red (`terminal.ansiRed`).

This example shows the icon for a database planning task.

```jsonc
{
  "tasks": [
    {
      // Other task settings
      "icon": {
        "id": "database",
        "color": "terminal.ansiGreen"
      }
    }
  ]
}
```
