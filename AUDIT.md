# Fork review

This fork preserves the community’s conditional integer multiplication result and its finite reproduction machinery. At `f567884` the tree contained 21,161 tracked files (866,692,003 bytes), including 20,113 under `research/`. I inventoried the entire tree by content and inspected the publication path, build targets, workflows, selected verifier and archived records in detail. This is an engineering review. I have not independently proved the result or reviewed every line of every contributed experiment.

## Findings

- The selected record names #799. The contributor guide pointed to #741, the CI guide to #626 and the reproduction guide to #596. The 500-line README mixed current instructions with a long history of conditional claims.
- The fast verifier accepted the current record and all nine historical records. It used a process-wide integer parsing override, read complete files into memory for hashing and had two inventory walkers with inconsistent symlink checks. Duplicate JSON fields could silently replace earlier values. A mistyped manifest format fell through to legacy handling.
- Separate suites already exercise individual constructions, patches, Lean packages and historical artifacts. They do not provide a small, typed check of every selection record. Passing the fast check alone establishes neither a cold replay nor the remaining all-size assumptions.
- There are 68 files over 1 MiB. Source archives, captures, negative results and repeated cross-platform receipts can be hash-bound evidence. Removing or recompressing them without tracing every dependency would undermine the project. Preserve the research data, source-specific notices, upstream manuscript, Apache license, CC0 records, contributor credits and checkpoints.

## Plan

Keep the existing `check(record, root)` and command line. Unify path validation, reject ambiguous inputs and stream source hashing. Add regression fixtures and a deterministic summary build covering both formats. Run those checks alongside upstream CI and give the selected cold replay its own run on this branch. Move the original long-form overview into a linked historical document with working paths and correct the current entry points. Do not change scientific claims, close upstream reviews or publish a release.

Fork maintenance and tests were prepared with OpenAI Codex. The original contributors retain credit for their work.

## Verification finding

The #741 integration record pins the older CI guide by hash. The first replay caught a change to that file. Restored its original bytes and moved the current links to the README. Local reconciliation then passed all 549 ledger entries. The selection checks now run that reconciliation too. All 1,077 gzip streams decoded without errors.
