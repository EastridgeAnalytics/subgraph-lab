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

Nothing reads from or writes to the master graph except `relate pull`, `relate push` and the Bolt fallback in
`lab/`, and the confirmed push is the only path that writes: the app's Review and push,
`python -m lab push RUN_ID --confirm`, or `apply_push` with `LAB_PERSON_CONFIRMS` off. By default an agent's
`apply_push` only asks, and a person confirms (decision 54). The one exception is outside the lab:
`python -m generator.load` fills an empty database with the demo seed, and refuses one that holds anything else
(decision 52).
