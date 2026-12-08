"""The simulator and the generator (page 09, "The simulator"). The data track owns this package: the world, the scenarios
and the quarter's returning customers, the customer model and its action mask, the logged agent with its planted patterns
and its exact propensities, the oracle and a random policy, the scorecard, the splits, the writer of the frames, and the
seed loader. The surface the other tracks call: `writer.generate`, `writer.read_frames`, `writer.build_frames`,
`writer.scenarios_from_frames`, `simulator.simulate`, `simulator.replay`, `simulator.view_of`, `simulator.allowed_actions`,
the three policies, `scorecard.score`, `splits.assign_splits`, and `loader.load`.
"""
