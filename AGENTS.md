## About

`baffle` is a transactional rules engine for composable event-driven simulations.

This is a very new exploratory package. When suggesting or making changes, do not worry about backwards compatibility. It is ok to change things significantly. We're iteratively developing this package. We should be open to and embrace learning that our decision were wrong and change them, rather than hacking around them or adding complexity, abstraction, and redirection.

## Tools

Use `uv` to run commands and manage dependencies.

```shell
uv run python <script>
uv add <package-name>
```

## Coding Conventions

- Prefer modern Python typing conventions like `list[str]`
- Don't import `annotations` from `__future__`
- Add a blank line after scope blocks
- Write useful comments that explain the "why"
- Always prefer immediate failure/error (do not perform excessive error handling that can hide bugs)
