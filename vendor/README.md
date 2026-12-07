# vendor/deebot_client

**Generated. Do not edit by hand.**

`deebot_client` comes from [DeebotUniverse/client.py](https://github.com/DeebotUniverse/client.py)
(GPL-3.0, licence in `LICENSE.txt`), pinned by `UPSTREAM.json`. Everything we
add or change ourselves lives in `overlay/deebot_client/` one level up and is
copied on top after extraction, so an upstream bump never conflicts with our
patches.

```
python scripts/sync_vendor.py --tag 18.8.0    # rebuild (download + overlay + lock)
python scripts/sync_vendor.py --check         # what CI runs
```

`--check` fails if a vendored file was edited, deleted or added by hand, if an
overlay file is missing from the tree, or if the lock does not match. When
upstream renames something our overlay touches, `git diff vendor/` after a sync
shows exactly what changed and what to re-apply.

This tree is a **reference snapshot**: the integration does not import it and
HACS does not ship it. It exists so patches can be written against real upstream
code, and so `scripts/upstream_diff.py` can report what a new tag changed in the
files we consume. It cannot replace the installed library at runtime - the
`deebot_client.rs` module is a compiled pyo3 extension and this sdist ships no
binaries; see `docs/FORK.md`.
