-- SPDX-License-Identifier: GPL-3.0-or-later
import Lean

set_option warningAsError true

namespace RCMS

structure Reported where
  lower : Option Rat
  estimate : Option Rat
  upper : Option Rat
  deriving DecidableEq

-- RatioInput.reversed negates log effects or takes reciprocals on the ratio scale.
def reverseValue (ratioScale : Bool) (x : Rat) : Rat :=
  if ratioScale then 1 / x else -x

def reverse (ratioScale : Bool) (input : Reported) : Reported :=
  ⟨input.upper.map (reverseValue ratioScale),
   input.estimate.map (reverseValue ratioScale),
   input.lower.map (reverseValue ratioScale)⟩

theorem reverse_value_involutive (ratioScale : Bool) (x : Rat) :
    reverseValue ratioScale (reverseValue ratioScale x) = x := by
  cases ratioScale <;> simp [reverseValue, Rat.div_def, Rat.inv_inv] <;> grind

theorem reverse_involutive (ratioScale : Bool) (input : Reported) :
    reverse ratioScale (reverse ratioScale input) = input := by
  cases input
  simp [reverse, Option.map_map, Function.comp_def, reverse_value_involutive]

private theorem one_div_pos {x : Rat} (hx : 0 < x) : 0 < 1 / x := by
  simpa [Rat.div_def] using Rat.inv_pos.mpr hx

private theorem one_div_strictly_decreasing {x y : Rat} (hx : 0 < x) (hxy : x < y) :
    1 / y < 1 / x := by
  have hy : 0 < y := by grind
  apply (Rat.lt_div_iff hx).mpr
  have h := Rat.mul_lt_mul_of_pos_left hxy (one_div_pos hy)
  rwa [Rat.div_mul_cancel (Rat.ne_of_gt hy)] at h

theorem ratio_reversal_preserves_positive_order {low est high : Rat}
    (hlo : 0 < low) (hl : low < est) (hu : est < high) :
    ∃ l e u : Rat,
      reverse true ⟨some low, some est, some high⟩ = ⟨some l, some e, some u⟩ ∧
      0 < l ∧ l < e ∧ e < u := by
  exact ⟨1 / high, 1 / est, 1 / low, rfl, one_div_pos (by grind),
    one_div_strictly_decreasing (by grind) hu, one_div_strictly_decreasing hlo hl⟩

theorem log_reversal_preserves_order {low est high : Rat} (hl : low < est) (hu : est < high) :
    ∃ l e u : Rat,
      reverse false ⟨some low, some est, some high⟩ = ⟨some l, some e, some u⟩ ∧
      l < e ∧ e < u := by
  refine ⟨-high, -est, -low, rfl, ?_⟩
  grind

-- AnalysisUnit.calculate_se_if_possible gives the upper half-width first priority.
def reconstructSE (input : Reported) (sourceMultiplier : Rat) : Option Rat :=
  match input.lower, input.estimate, input.upper with
  | _, some centre, some high => some ((high - centre) / sourceMultiplier)
  | some low, some centre, none => some ((centre - low) / sourceMultiplier)
  | some low, none, some high => some ((high - low) / (2 * sourceMultiplier))
  | _, _, _ => none

def chosenSE (input : Reported) (entered sourceMultiplier : Option Rat)
    (outputMultiplier : Rat) : Option Rat :=
  entered.orElse fun () => reconstructSE input (sourceMultiplier.getD outputMultiplier)

theorem recorded_source_makes_se_independent_of_output (input : Reported)
    (entered : Option Rat) (source output1 output2 : Rat) :
    chosenSE input entered (some source) output1 = chosenSE input entered (some source) output2 := rfl

theorem supplied_se_takes_precedence (input : Reported) (se output : Rat) (source : Option Rat) :
    chosenSE input (some se) source output = some se := rfl

theorem symmetric_interval_recovers_se (centre se m : Rat) (hm : m ≠ 0) :
    reconstructSE ⟨some (centre - m * se), some centre, some (centre + m * se)⟩ m = some se ∧
    reconstructSE ⟨some (centre - m * se), some centre, none⟩ m = some se ∧
    reconstructSE ⟨some (centre - m * se), none, some (centre + m * se)⟩ m = some se := by
  have htwo : (2 : Rat) * m ≠ 0 := by grind
  have h1 : (centre + m * se - centre) = se * m := by grind
  have h2 : (centre - (centre - m * se)) = se * m := by grind
  have h3 : (centre + m * se - (centre - m * se)) = se * (2 * m) := by grind
  simp [reconstructSE, h1, h2, h3, Rat.mul_div_cancel, hm, htwo]

def waldLimit (lower : Bool) (centre se multiplier : Rat) : Rat :=
  if lower then centre - multiplier * se else centre + multiplier * se

theorem larger_multiplier_widens_interval (centre se lo hi : Rat)
    (hse : 0 ≤ se) (hm : lo ≤ hi) :
    waldLimit true centre se hi ≤ waldLimit true centre se lo ∧
    waldLimit false centre se lo ≤ waldLimit false centre se hi := by
  have h := Rat.mul_le_mul_of_nonneg_right hm hse
  simp only [waldLimit, if_true, Bool.false_eq_true, if_false]
  grind

def reportedLimit (lower : Bool) (input : Reported) (entered : Option Rat)
    (source output : Rat) : Option Rat :=
  let original := if lower then input.lower else input.upper
  if entered.isNone && source == output && original.isSome then original else
    match chosenSE input entered (some source) output with
    | none => original
    | some se => input.estimate.map (fun centre => waldLimit lower centre se output)

theorem reported_limits_at_source_confidence (low high source : Rat) (centre : Option Rat) :
    reportedLimit true ⟨some low, centre, some high⟩ none source source = some low ∧
    reportedLimit false ⟨some low, centre, some high⟩ none source source = some high := by
  simp [reportedLimit]

private def number (x : Option Rat) : String :=
  x.map toString |>.getD "-"

private def fields (input : Reported) : List String :=
  [number input.lower, number input.estimate, number input.upper]

private def emit (kind : String) (values : List String) : IO Unit :=
  IO.println (String.intercalate "\t" (kind :: values))

private def masks (low centre high : Rat) : List Reported :=
  [none, some low].flatMap fun lo =>
    [none, some centre].flatMap fun est =>
      [none, some high].map fun hi => ⟨lo, est, hi⟩

def fixtures : IO Unit := do
  for (ratio, lo, centre, hi) in ([(true, 1/3, 3/4, 5/2), (true, 1/16, 1, 32),
      (false, -3/2, 0, 9/4), (false, 2/3, 5/4, 4)] : List (Bool × Rat × Rat × Rat)) do
    for input in masks lo centre hi do
      emit "reverse" ([toString ratio] ++ fields input ++ fields (reverse ratio input))
  for centre in ([-3/2, 0, 2] : List Rat) do
    for input in masks (centre - 1/2) centre (centre + 1) do
      for recorded in ([none, some (2/3)] : List (Option Rat)) do
        for (source, output) in ([(1, 2), (2, 1), (2, 2)] : List (Rat × Rat)) do
          emit "wald" (fields input ++
            [number recorded, toString source, toString output,
             number (chosenSE input recorded (some source) output),
             number (reportedLimit true input recorded source output),
             number (reportedLimit false input recorded source output)])

end RCMS

def main : IO Unit := RCMS.fixtures
