# Code quality

Split modules by responsibility, not by method count: argument parsing and dispatch,
external input/output, pure logic, state. Keep pure logic free of I/O so tests can call
it without a network or a disk; that separation is what makes the tests in
`references/cli-testing.md` cheap.

## Structure

- `main` only parses arguments, calls a handler, and lets `run_cli` turn the result or the
  exception into the standard JSON. Business logic inside `main` cannot be reused or tested.
- Functions do one thing, carry names that say what, stay under roughly 30 lines; modules
  stay under roughly 300, except the copied `auth_template.py`. Longer units are usually
  two responsibilities sharing a file.
- Do not slice code into per-HTTP-method files just because the API has methods; cut where
  responsibilities differ.
- Separate blocks with `# --- Name ---` banners so a reader can scan for a section; the
  templates use them, keep the style.

## Documentation and typing

- Every module starts with a docstring saying what it owns, its dependencies (if it is
  imported rather than run), and any contract it holds. This replaces the missing PEP 723
  block in imported modules and tells the next author what not to break.
- Comment only where the reason is not visible in the code (for example why redirects are
  refused); a comment restating the line costs attention and buys nothing.
- Annotate function signatures; name constants instead of repeating literals, so a policy
  change is one edit.

## Output and errors

- Follow the output contract in `references/cli-contract.md`.
- Raise the dedicated `CliError` with a machine code for expected failures. Do not print or
  re-raise raw exceptions; `run_cli` owns the mapping.
- Exit codes follow the contract: 0, 1, 2 as in `references/cli-contract.md`.

## Guards on the write path

A pre-check that protects a state-changing call exists to make "I verified before writing"
true, so it must fail closed - an unexpected answer aborts the write instead of passing
through it:

- Accept only the exact shape the guard is about: a "the object exists" guard should
  require a JSON object, because a gateway envelope, `true` or `[]` under the same 200
  does not prove existence, and letting them through fires the write the guard was
  supposed to stop (e.g. registering a brand-new object for a mistyped name).
- A status carries business meaning only when the API documentation gives it that
  meaning. Mapping every 400 to "not found" turns genuine request and proxy failures into
  a confident wrong answer ("the system does not know that object"); if the docs define
  400 as invalid request data, keep it `api_error` with the masked body, and reserve the
  absent verdict for the statuses the docs actually document as such.

## Independence from the reference material

The generated code must not depend on the names, hosts or contents of the sample specs
and reference skills this toolkit was built from; take the patterns, write your own values.
Copying sample identifiers drags someone else's environment into a new skill and breaks
the first time it is used elsewhere.
