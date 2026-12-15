# Worked case for preflight a mathematical edition

One named bound and one named proposition resolve two statement references.

Duplicate the bound label and add a reference to an absent lemma. Even if the printed numbers look plausible, both targets must be flagged.

```pycon
>>> from collections import Counter
>>> def unresolved(labels, targets):
...     definitions = Counter(labels)
...     return sorted(target for target in targets if definitions[target] != 1)
>>> labels = ["eq:bound", "prop:gap"]
>>> unresolved(labels, ["eq:bound", "prop:gap"])
[]
>>> unresolved([*labels, "eq:bound"], ["eq:bound", "prop:gap", "lem:missing"])
['eq:bound', 'lem:missing']

```

This is an original, synthetic exercise. The [pinned public entry point](https://github.com/ActiveInferenceInstitute/aii-publish/blob/077b877b2be72bd6bf791c0a5f3e8071feb71d13/README.md) supplies project context for the method. Execute a native path separately if a claim depends on that path.
