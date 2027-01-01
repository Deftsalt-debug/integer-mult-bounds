# Conditional bounds for integer multiplication

This fork preserves the [community project](https://github.com/CrocSwap/integer-mult-bounds) maintained by Douglas Colkitt. It studies a conditional running time of $O(n(\log n)^{1-\kappa})$ under the original OpenAI #109 framework.

At this snapshot the [selected record](certificates/selected-result.json) gives **κ = 0.001661634653669567**. Jeremy Kothe’s #799 builds on Chafik Boukhalfa’s #741 frames and the earlier source-gauge construction, with DreamingOfClouds’ #589 improvement on eumemic’s #555 supplier. See the [full contributor record](CONTRIBUTORS.md).

The [review](docs/research/community-frontier799-review.md) explains the finite construction. All-size compilation, common labels and mutable sources, whole-call hosting, precision, tape and analytic transfer remain conditional. These checks do not prove the full multiplication theorem or measure practical speed.

## Reproduce

Use Python 3.11+ with assertions enabled. For retained Python tools and E8 shell verifiers, see the [checked launcher](docs/reproducibility.md#running-retained-tools). From the repository root, choose the check you need.

| Command | Coverage |
| --- | --- |
| `make selected-record-check` | Verify the selected certificate, source files and proof supplements offline. |
| `make verify-selection` | Lint and typecheck the verifier, test both manifest formats and write `build/selection.json` for the current and historical records. Requires `python3 -m pip install ruff==0.14.10 mypy==1.19.1`. |
| `make frontier799-verify` | Rebuild the selected finite construction, including its ancestry. Requires a C++17 compiler, Boost headers and `python3 -m pip install numpy sympy scipy`. |
| `make verify` | Run the broader historical arithmetic, producer, patch and test suite. Allow substantial time and disk space. |

The [#799 replay](.github/workflows/frontier799.yml), [record checks](.github/workflows/selection.yml) and [historical matrix](.github/workflows/verify.yml) run separately. The [older CI guide](docs/ci-verification.md) is evidence pinned to the #626 era.

Open a draft PR to run the full historical matrix on a feature branch. The matrix, publication checks, bit elimination, bit reuse, early reset and graded box checks run on PRs, main and tags. The selected #799 replay keeps its file filters on PRs and main. To run one early, select the branch under **Actions → Run workflow**. A new commit supersedes an unfinished run of the same workflow on the same PR. Other specialist workflows keep their own triggers.

[Reproduction guide](docs/reproducibility.md) · [Historical overview and patches](docs/selection-history.md) · [Review ledger](docs/research/pr-ledger.md) · [Contributing](CONTRIBUTING.md)

## Attribution

Use [CITATION.cff](CITATION.cff), the specific commit and the contributions you relied on. The project uses [Apache-2.0](LICENSE). Keep the [notices](NOTICE) and source-specific terms, including CC0 for bundled RaD material. The [pinned manuscript](upstream/manifest.json) is unchanged. This fork has no official OpenAI endorsement.
