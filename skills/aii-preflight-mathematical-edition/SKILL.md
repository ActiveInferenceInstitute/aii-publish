---
name: aii-preflight-mathematical-edition
description: "Check a prepared mathematical edition for duplicate labels, missing references, and unresolved targets before rendering."
---


# Preflight a mathematical edition

Check a prepared mathematical edition for duplicate labels, missing references, and unresolved targets before rendering.

## Procedure

1. Collect labels and targets from the trusted source, retaining file and line locators. Confirm which enumerated statement types require explicit labels.
2. Flag duplicate label definitions before resolving references. Resolve a reference only when exactly one eligible definition exists.
3. Report the edition check and its file set. Run bibliography, rendering, and mathematical verification separately where required.

## Stop condition

Block numbering signoff when a required label is missing or when a label has more than one definition.

## Worked case

Use the [worked case](references/worked-case.md) to check a known input and see how the result changes under the negative control.

## Inputs

- Trusted manuscript sources in edition order and the label convention
- Reference index and declared scope of required labels

## Expected outputs

- A source-location index for statements, valid references and edition blockers
- Separate record of omitted render, proof and bibliography checks

## Sources

- <https://github.com/ActiveInferenceInstitute/aii-publish/blob/077b877b2be72bd6bf791c0a5f3e8071feb71d13/README.md>
