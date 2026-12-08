Read `architecture-docs/README.md` first, then the pages it lists, before reading or changing any code.

`architecture-docs/99-build-status.md` says what is built, partly built and not. A change that builds, changes or
removes a piece updates that page in the same commit. A change that makes any page wrong changes the page in the
same commit.

Building it? `architecture-docs/97-development-plan.md` is the plan. The director runs it; builders read their
brief and the pages it names.

`demo/` is the judge-facing walkthrough and the committed store. `demo/build_walkthrough.py` remakes the pages and
figures from the screenshots that `demo/walk.py` takes; change the text there, not in the generated files.
`about.html` at the root is the plain-English page; `demo/build_about.py` builds it from `demo/about/`. Never edit it by hand.

Never write a number that has not been measured as if it had been. Tag it "to measure". When it is measured, say
which run produced it.

The lab's core (`lab/` but `lab/packs/`) names no use case and imports no pack and no model example; each worked
example is a folder under `lab/packs/` (decisions 77 and 86, `tests/core/test_import_direction.py`).

Nothing reads from or writes to the master graph except `relate pull`, `relate push` and the Bolt fallback in
`lab/`, and the confirmed push is the only path that writes: the app's Review and push (or the Next action screen's
push), `python -m lab push RUN_ID --confirm` (or `python -m lab.packs.next_action push RUN_ID --confirm`), or
`apply_push` (`next_action_apply_push`) with `LAB_PERSON_CONFIRMS` off. By default an agent's push tool only asks,
and a person confirms (decision 54). The exceptions are outside the lab, the two seed loaders:
`python -m lab.packs.fraud.generator.load` and `python -m lab.packs.next_action load` each fill an empty database with
their demo seed and refuse one that holds anything else (decisions 52 and 59), unless told `--alongside` the other
example's seed (decision 84, waiting on the owner).
