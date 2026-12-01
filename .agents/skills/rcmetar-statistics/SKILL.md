---
name: rcmetar-statistics
description: Use when changing TSA information size, Reitsma specificity, reported ratio reversal, or Wald standard errors and intervals. Check Lean proofs against the R and Python implementations.
---

# RCMetaR statistical formulas

Run from the repository root. Install [Lean through elan](https://lean-lang.org/install/manual/), with `lean` on PATH, and use the repository's pinned R runtime. [lean-toolchain](../../../tests/formal/rcmetar/lean-toolchain) selects Lean 4.27.0. The check uses Lean's bundled library and base R. Set `RCMS_LEAN` to an absolute Lean executable path if using a standalone distribution.

```text
Rscript --vanilla tests/formal/rcmetar/check.R
```

The command checks [Statistics.lean](../../../tests/formal/rcmetar/Statistics.lean), then runs the current checkout's R functions against exact rational fixtures emitted by Lean. Preserve the command, Lean and R versions, transcript, and first discrepant input. Expect 324 TSA fixtures, 35 interval fixtures, and 27 covariance fixtures. The TSA checks exercise both alpha tails, calculated and manual targets, and both participant-scale and HR information. [check.R](../../../tests/formal/rcmetar/check.R)

## Coverage and sync

Verified R source at commit `f074a6b7473fd6befe9a8b7524c85c44c36200da`.

| R functions | Lean property | Why it matters |
| --- | --- | --- |
| [`.tsa.diversity`](../../../r/RCMetaR/R/trial_sequential_analysis.R#L483) | For every nonempty list of positive within-study variances and nonnegative τ², D² is in [0, 1), is zero at τ² = 0, and cannot fall as τ² increases. | The adjustment needs a positive denominator and higher heterogeneity should raise the information target. |
| [`.tsa.design`](../../../r/RCMetaR/R/trial_sequential_analysis.R#L501) | A calculated size is positive for a positive squared quantile sum, positive variance and nonzero anticipated effect. Reversing the effect sign leaves the size unchanged. Increasing the selected heterogeneity below one cannot reduce the adjusted size, and rounding the participant target up never understates it. | The wrong sign, denominator, or rounding can bring the trial sequence to its target too soon. |
| [`rcmetar.reitsma.fpr.interval.to.specificity`](../../../r/RCMetaR/R/reitsma_methods.R#L76) | Complementing and exchanging endpoints preserves order and the unit interval. Applying the conversion twice gives the input. | A complement without exchanging endpoints can put the lower limit above the estimate. |
| [`rcmetar.reitsma.covariance.to.specificity`](../../../r/RCMetaR/R/reitsma_methods.R#L82) | The sign change negates the cross-covariances and preserves the variances, determinant, symmetry and nonnegative quadratic forms. | The transform must reverse the reported association while retaining a valid covariance. |

Lean proves these properties over exact rationals with the stated hypotheses and no list-length bound. The R check compares finitely many floating-point results with a tolerance. It covers the mapping of the information-size formula, not the validity of quantiles, fitted variances, log and inverse-link kernels, or spending boundaries. Use the existing R authority and golden checks for those paths. [Statistical authority decision](../../../docs/adr/0001-delegate-statistical-decisions-to-authority-packages.md) · [TSA methods decision](../../../docs/adr/0011-implement-trial-sequential-analysis-over-metafor-and-gsdesign.md)

## When a check fails

Use the printed inputs to replay the failing R call. If it violates the stated property, retain the counterexample and inspect its source function. If the theorem no longer models the intended formula, reconcile the change with the linked architecture decision before editing the Lean model or generating new fixtures. Keep float tolerances separate from any change to the mathematical statement.

```text
git diff f074a6b7473fd6befe9a8b7524c85c44c36200da -- r/RCMetaR/R/trial_sequential_analysis.R r/RCMetaR/R/reitsma_methods.R
Rscript --vanilla tests/formal/rcmetar/check.R --mutations
```

The mutation run loads changed copies in separate R environments in memory. It rejects reversed diversity, a missing inflation factor, a signed instead of squared denominator, incorrect rounding on each information axis, unreversed interval endpoints, and unchanged covariance signs. It finishes by rechecking the original sources. Advance the sync commit only after confirming that the proofs and fixtures still describe the covered functions. Use `/maintain-formal-verification-skill` after changes that bypassed this check.

## RCMS ratio and Wald algebra

From the repository root, run `uv run python tests/formal/rcmetar/check_algebra.py`. Use `--mutations` to exercise the negative controls. Reuse the same Lean toolchain. [Lean proofs](../../../tests/formal/rcmetar/Algebra.lean) · [Python conformance check](../../../tests/formal/rcmetar/check_algebra.py)

| Python owner | Exact property and coverage |
| --- | --- |
| [`RatioInput.reversed`](../../../src/rc_metastudio/ratio_data.py) and [`AnalysisUnit.ratio_input`](../../../src/rc_metastudio/project/study.py) | Reversing arms twice recovers the input, including missing fields. The reversed interval stays ordered on both scales and remains positive on the ratio scale for positive inputs. The fixture check verifies that source, source confidence, person-time unit and supplied log SE travel with the reported effect. |
| [`AnalysisUnit`](../../../src/rc_metastudio/project/study.py) | With a recorded source multiplier, output confidence cannot change the reconstructed SE. A supplied SE takes precedence. Without one, entered bounds are preserved at the source confidence. The width formulas recover the SE from symmetric Wald intervals, and for a nonnegative SE a larger output multiplier cannot narrow the reconstructed interval. The fixtures also cover all three reconstruction branches, partial inputs, asymmetric entered bounds, and preview replacement. |

The Python baseline at `f074a6b7473fd6befe9a8b7524c85c44c36200da` and the shared Wald implementation introduced with this check passed the same 176 finite fixtures. Lean proves the specified equations over exact rationals. The Python check exercises floating-point behavior for those fixtures and rejects incorrect bound swapping, lost log negation, use of the output multiplier instead of the source multiplier, and discarded supplied SE. The equations take the normal quantile multiplier as an input. The existing confidence validation and statistical authority checks cover the quantile and package behavior.
