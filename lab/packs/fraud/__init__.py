"""The fraud example (pages 01 to 06): a demo bank's accounts that pay each other and share devices, emails and
addresses; risk factors, account and community scores, alerts and summaries, reviewed and pushed back to Neo4j.

A pack, on by default (`LAB_PACKS=fraud`, decision 57), and the one that holds the lab's own runs (`LAB_RUNS`): its
`Run` is `lab.Run`, its pipeline is what the worker and `python -m lab run` run, and its thirteen routes (with the
core's seven, the lab's twenty), nine MCP tools and seven screens are the lab's as the judges see them. `generator/` is the demo bank, `factors/` its factor and policy
files, `roundtrip/` its side of the round trip, `run.py` the facade the model examples call.
"""

LAB_RUNS = True  # this pack's runs are the lab's own (`lab.packs.default`)
