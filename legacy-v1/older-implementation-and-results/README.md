# Older implementation and results

**Legacy v1 · Abdullah and Montasser · November 2026**

This is the earlier Windows classroom prototype and its development evidence, before the project moved to Maya's pipeline. Use it for the thesis sections on design evolution, implementation and earlier validation. Use the [three-writer handoff](../../research/benchmarking-handoff/README.md) for the later Luna, Claude and Gemini results.

| Thesis need | Start here |
| --- | --- |
| Explain how the earlier application worked | [Pipeline and implementation](PIPELINE.md) |
| Cite earlier metrics and qualify the findings | [Historical results and limitations](RESULTS.md) |
| Inspect what the team implemented | [Selected original source](source/) and [notebook snapshots](notebooks/) |
| Trace the reported numbers | [Numeric evidence and source fingerprints](evidence/) |

The source files preserve the implementation from the shared November handoff, with portable line endings. The notebooks contain source cells. The archived Colab notebook SHA-256 matches the later execution receipt. The Hough notebook replaces workstation paths with a placeholder documented in [notebook provenance](evidence/notebook-provenance.json). The selected files are for thesis inspection and depend on other modules in the original application tree. The numeric exports retain the recorded results and omit raw lecture uploads, private classroom records, credentials and full provider journals.

To pull the material on an existing checkout, run `git switch benchmarking` followed by `git pull --ff-only origin benchmarking`. This archive also comes with a fresh clone of the `benchmarking` branch.
