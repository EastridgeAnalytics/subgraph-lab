# examples

Five open-source models on the slice. Four are the library's own example with the data swapped for the slice and
the ending changed to two lines, `lab.stage(df)` and `lab.push()`. Each is under 100 lines and runs on CPU. Page
[03](../architecture-docs/03-models-and-adapters.md) says how the slice reaches them. The point is the ending.
Bring any model, stage its table, push.

An example sits on the lab's core and may import it; the core never imports an example (decision 86). The Node2Vec
training loop is the core's (`lab/mapping/embed.py`), so the map ([10](../architecture-docs/10-maps-and-gnns.md)) and
this example run the same one.

| Example | Taken from | Gives | Runs on | Test |
|---|---|---|---|---|
| `node2vec/` | PyTorch Geometric's `examples/node2vec.py` | An embedding per account; the first pass runs it on every pull | Any graph: `embed` takes anything with an edge index and a node count. Its ending stages the fraud example's accounts | `tests/fraud/test_first_pass.py` |
| `tgn/` | PyTorch Geometric's `examples/tgn.py` | A temporal score per account, registered as the `tgn` factor. Over `LAB_TGN_MAX_ACCOUNTS` accounts it trains nothing and says why | The fraud example's graph | `tests/fraud/test_tgn.py` |
| `lpformer/` | PyTorch Geometric's `examples/lpformer.py` | A link-prediction score per account, with the accounts it is predicted to link to as its evidence, registered as the `lpformer` factor. Over `LAB_LPFORMER_MAX_ACCOUNTS` accounts it writes nothing and says why | The fraud example's graph | `tests/fraud/test_lpformer.py` |
| `velocity/` | Nixtla's statsforecast quick start | A forecast per account, registered as the `velocity_anomaly` factor | The fraud example's graph | `tests/fraud/test_velocity.py` |
| `networkx/` | NetworkX's `louvain_communities` and `simple_cycles`, on the lab's own community and cycle code | Communities and money cycles | The fraud example's graph | `tests/fraud/test_networkx_example.py` |

Each file's docstring says what changed from the library's version.
