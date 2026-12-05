# Contributing

Issues and pull requests are welcome. Useful directions: shaly-sand saturation models,
environmental corrections, LAS 3.0 and DLIS readers, multi-mineral solvers, more QC rules.

1. Fork the repo and create a branch.
2. `pip install -e ".[dev]"`
3. Add tests for new behaviour (synthetic wells with known answers are in `welllog.synthetic`); run `pytest -q`.
4. For any new equation, cite the original source in the docstring and the README.

Only contribute LAS files you are allowed to redistribute.
