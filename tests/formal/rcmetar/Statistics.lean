-- SPDX-License-Identifier: GPL-3.0-or-later
import Lean

set_option warningAsError true

namespace RCMetaR

private theorem div_pos {a b : Rat} (ha : 0 < a) (hb : 0 < b) : 0 < a / b := by
  rw [Rat.div_def]
  exact Rat.mul_pos ha (Rat.inv_pos.mpr hb)

private theorem div_numerator_mono {a b d : Rat} (hab : a ≤ b) (hd : 0 < d) :
    a / d ≤ b / d := by
  simpa only [Rat.div_def] using
    Rat.mul_le_mul_of_nonneg_right hab (Rat.le_of_lt (Rat.inv_pos.mpr hd))

private theorem div_denominator_antitone {n a b : Rat} (hn : 0 ≤ n)
    (ha : 0 < a) (hab : a ≤ b) : n / b ≤ n / a := by
  have hb : 0 < b := by grind
  have hna : 0 ≤ n / a := by
    rw [Rat.div_def]
    exact Rat.mul_nonneg hn (Rat.le_of_lt (Rat.inv_pos.mpr ha))
  have hmul := Rat.mul_le_mul_of_nonneg_left hab hna
  rw [Rat.div_mul_cancel (Rat.ne_of_gt ha)] at hmul
  apply Rat.not_lt.mp
  intro h
  exact (Rat.not_lt.mpr hmul) ((Rat.lt_div_iff hb).mp h)

-- .tsa.diversity sums inverse within-study and random-effects variances.
def precision (tauSquared : Rat) : List Rat → Rat
  | [] => 0
  | v :: vs => 1 / (v + tauSquared) + precision tauSquared vs

theorem precision_nonnegative (vs : List Rat) (tauSquared : Rat)
    (hv : ∀ v ∈ vs, 0 < v) (ht : 0 ≤ tauSquared) :
    0 ≤ precision tauSquared vs := by
  induction vs with
  | nil => exact Rat.le_refl
  | cons v vs ih =>
    have hhead := hv v (by simp)
    have htail := ih (fun w hw => hv w (List.mem_cons_of_mem _ hw))
    have hterm := div_pos (a := 1) (by decide) (show 0 < v + tauSquared by grind)
    simp only [precision]
    grind

theorem precision_positive (vs : List Rat) (tauSquared : Rat)
    (hne : vs ≠ []) (hv : ∀ v ∈ vs, 0 < v) (ht : 0 ≤ tauSquared) :
    0 < precision tauSquared vs := by
  cases vs with
  | nil => exact False.elim (hne rfl)
  | cons v vs =>
    have hhead := hv v (by simp)
    have htail := precision_nonnegative vs tauSquared
      (fun w hw => hv w (List.mem_cons_of_mem _ hw)) ht
    have hterm := div_pos (a := 1) (by decide) (show 0 < v + tauSquared by grind)
    simp only [precision]
    grind

theorem precision_antitone (vs : List Rat) (lo hi : Rat)
    (hv : ∀ v ∈ vs, 0 < v) (hlo : 0 ≤ lo) (horder : lo ≤ hi) :
    precision hi vs ≤ precision lo vs := by
  induction vs with
  | nil => exact Rat.le_refl
  | cons v vs ih =>
    have hhead := hv v (by simp)
    have htail := ih (fun w hw => hv w (List.mem_cons_of_mem _ hw))
    have hterm : 1 / (v + hi) ≤ 1 / (v + lo) :=
      div_denominator_antitone (by decide) (by grind) (by grind)
    simp only [precision]
    grind

def diversity (vs : List Rat) (tauSquared : Rat) : Rat :=
  max 0 (1 - precision tauSquared vs / precision 0 vs)

private theorem diversity_unclamped (vs : List Rat) (tauSquared : Rat)
    (hne : vs ≠ []) (hv : ∀ v ∈ vs, 0 < v) (ht : 0 ≤ tauSquared) :
    diversity vs tauSquared = 1 - precision tauSquared vs / precision 0 vs := by
  have hf := precision_positive vs 0 hne hv (by decide)
  have horder := precision_antitone vs 0 tauSquared hv (by decide) ht
  have hr : precision tauSquared vs / precision 0 vs ≤ 1 := by
    have h := div_numerator_mono horder hf
    rw [Rat.div_def (precision 0 vs), Rat.mul_inv_cancel _ (Rat.ne_of_gt hf)] at h
    exact h
  unfold diversity
  rw [Rat.max_def, if_pos (show 0 ≤ 1 - precision tauSquared vs / precision 0 vs by grind)]

theorem diversity_bounds (vs : List Rat) (tauSquared : Rat)
    (hne : vs ≠ []) (hv : ∀ v ∈ vs, 0 < v) (ht : 0 ≤ tauSquared) :
    0 ≤ diversity vs tauSquared ∧ diversity vs tauSquared < 1 := by
  have hf := precision_positive vs 0 hne hv (by decide)
  have hr := precision_positive vs tauSquared hne hv ht
  have hpos := div_pos hr hf
  constructor
  · unfold diversity
    rw [Rat.max_def]
    split <;> grind
  · rw [diversity_unclamped vs tauSquared hne hv ht]
    grind

theorem diversity_zero (vs : List Rat) (hne : vs ≠ []) (hv : ∀ v ∈ vs, 0 < v) :
    diversity vs 0 = 0 := by
  have hf := precision_positive vs 0 hne hv (by decide)
  rw [diversity_unclamped vs 0 hne hv (by decide), Rat.div_def,
    Rat.mul_inv_cancel _ (Rat.ne_of_gt hf)]
  grind

theorem diversity_monotone (vs : List Rat) (lo hi : Rat) (hne : vs ≠ [])
    (hv : ∀ v ∈ vs, 0 < v) (hlo : 0 ≤ lo) (horder : lo ≤ hi) :
    diversity vs lo ≤ diversity vs hi := by
  have hhi : 0 ≤ hi := by grind
  rw [diversity_unclamped vs lo hne hv hlo, diversity_unclamped vs hi hne hv hhi]
  have h := div_numerator_mono (precision_antitone vs lo hi hv hlo horder)
    (precision_positive vs 0 hne hv (by decide))
  grind

-- .tsa.design supplies the squared normal quantile sum and the effect on its design scale.
def requiredUnadjusted (hr : Bool) (zSquared variance delta : Rat) : Rat :=
  if hr then zSquared / delta ^ (2 : Nat) else 4 * zSquared * variance / delta ^ (2 : Nat)

def inflation (heterogeneity : Rat) : Rat := 1 / (1 - heterogeneity)

def requiredAdjusted (base heterogeneity : Rat) : Rat := base * inflation heterogeneity

theorem required_ignores_effect_direction (hr : Bool) (zSquared variance delta : Rat) :
    requiredUnadjusted hr zSquared variance (-delta) =
    requiredUnadjusted hr zSquared variance delta := by
  have hs : (-delta) ^ (2 : Nat) = delta ^ (2 : Nat) := by grind
  simp [requiredUnadjusted, hs]

theorem required_positive (hr : Bool) (zSquared variance delta : Rat)
    (hz : 0 < zSquared) (hv : 0 < variance) (hd : delta ≠ 0) :
    0 < requiredUnadjusted hr zSquared variance delta := by
  have hs : 0 < delta ^ (2 : Nat) := by
    by_cases hp : 0 < delta
    · exact Rat.pow_pos hp
    · have hn : 0 < -delta := by grind
      have h := Rat.pow_pos (n := 2) hn
      have heq : (-delta) ^ (2 : Nat) = delta ^ (2 : Nat) := by grind
      rwa [heq] at h
  cases hr
  · exact div_pos (Rat.mul_pos (Rat.mul_pos (by decide : (0 : Rat) < 4) hz) hv) hs
  · exact div_pos hz hs

theorem required_adjusted_monotone (base lo hi : Rat) (hb : 0 ≤ base)
    (horder : lo ≤ hi) (hhi : hi < 1) :
    requiredAdjusted base lo ≤ requiredAdjusted base hi := by
  unfold requiredAdjusted inflation
  exact Rat.mul_le_mul_of_nonneg_left
    (div_denominator_antitone (by decide) (by grind) (by grind)) hb

theorem required_adjusted_at_least_base (base h : Rat) (hb : 0 ≤ base)
    (hmin : 0 ≤ h) (hmax : h < 1) :
    base ≤ requiredAdjusted base h := by
  have hmono := required_adjusted_monotone base 0 h hb hmin hmax
  have hzero : requiredAdjusted base 0 = base := by
    unfold requiredAdjusted inflation
    grind
  rwa [hzero] at hmono

theorem participant_rounding_does_not_understate (target : Rat) :
    target ≤ (target.ceil : Rat) := by
  rw [Rat.ceil_eq_neg_floor_neg, Rat.intCast_neg]
  have h := Rat.floor_le (-target)
  grind

structure Interval where
  lower : Rat
  estimate : Rat
  upper : Rat
  deriving DecidableEq

-- rcmetar.reitsma.fpr.interval.to.specificity complements and reverses the bounds.
def specificity (fpr : Interval) : Interval :=
  ⟨1 - fpr.upper, 1 - fpr.estimate, 1 - fpr.lower⟩

theorem specificity_preserves_order_and_range (fpr : Interval)
    (hlo : 0 ≤ fpr.lower) (hest : fpr.lower ≤ fpr.estimate)
    (hupper : fpr.estimate ≤ fpr.upper) (hhi : fpr.upper ≤ 1) :
    0 ≤ (specificity fpr).lower ∧
    (specificity fpr).lower ≤ (specificity fpr).estimate ∧
    (specificity fpr).estimate ≤ (specificity fpr).upper ∧ (specificity fpr).upper ≤ 1 := by
  simp only [specificity]
  grind

theorem specificity_involutive (fpr : Interval) : specificity (specificity fpr) = fpr := by
  cases fpr
  simp only [specificity, Interval.mk.injEq]
  grind

structure Covariance where
  a : Rat
  b : Rat
  c : Rat
  d : Rat
  deriving DecidableEq

-- rcmetar.reitsma.covariance.to.specificity computes diag(1,-1) M diag(1,-1).
def specificityCovariance (m : Covariance) : Covariance := ⟨m.a, -m.b, -m.c, m.d⟩

def determinant (m : Covariance) : Rat := m.a * m.d - m.b * m.c

def quadratic (m : Covariance) (x y : Rat) : Rat :=
  x * (m.a * x + m.b * y) + y * (m.c * x + m.d * y)

theorem covariance_preserves_variances (m : Covariance) :
    (specificityCovariance m).a = m.a ∧ (specificityCovariance m).d = m.d := ⟨rfl, rfl⟩

theorem covariance_negates_cross_terms (m : Covariance) :
    (specificityCovariance m).b = -m.b ∧ (specificityCovariance m).c = -m.c := ⟨rfl, rfl⟩

theorem covariance_preserves_symmetry (m : Covariance) (hs : m.b = m.c) :
    (specificityCovariance m).b = (specificityCovariance m).c := by
  simp [specificityCovariance, hs]

theorem covariance_preserves_determinant (m : Covariance) :
    determinant (specificityCovariance m) = determinant m := by
  simp only [determinant, specificityCovariance]
  grind

theorem covariance_preserves_nonnegative_quadratic_form (m : Covariance)
    (hp : ∀ x y, 0 ≤ quadratic m x y) :
    ∀ x y, 0 ≤ quadratic (specificityCovariance m) x y := by
  intro x y
  have heq : quadratic (specificityCovariance m) x y = quadratic m x (-y) := by
    simp only [quadratic, specificityCovariance]
    grind
  rw [heq]
  exact hp x (-y)

private def emit (kind : String) (fields : List String) : IO Unit :=
  IO.println (String.intercalate "\t" (kind :: fields))

def fixtures : IO Unit := do
  for vs in ([[1/2, 1, 2], [2], [1/8, 4, 4, 16]] : List (List Rat)) do
    for (tauSquared, iSquared) in ([(0, 0), (1/8, 1/5), (3, 9/10)] : List (Rat × Rat)) do
      for hr in [false, true] do
        for random in [false, true] do
          for adjustment in ["d2", "i2", "none"] do
            for delta in ([-1/4, 1/4, 1/2] : List Rat) do
              let variance : Rat := 3/16
              let d := if random then diversity vs tauSquared else 0
              let h := if !random then 0 else if adjustment == "d2" then d
                else if adjustment == "i2" then iSquared else 0
              let base := requiredUnadjusted hr 1 variance delta
              emit "tsa" ([String.intercalate "," (vs.map toString), toString hr,
                toString random, adjustment] ++
                [tauSquared, iSquared, variance, delta, d, inflation h, base,
                 requiredAdjusted base h].map toString)
  let probabilities : List Rat := [0, 1/4, 1/2, 3/4, 1]
  for lo in probabilities do
    for point in probabilities do
      for hi in probabilities do
        if lo ≤ point && point ≤ hi then
          let s := specificity ⟨lo, point, hi⟩
          emit "interval" ([lo, point, hi, s.lower, s.estimate, s.upper].map toString)
  for a in ([1, 0, 3] : List Rat) do
    for d in ([1, 0, 4] : List Rat) do
      for b in ([-1, 0, 1/2] : List Rat) do
        let s := specificityCovariance ⟨a, b, b, d⟩
        emit "covariance" ([a, b, b, d, s.a, s.b, s.c, s.d].map toString)

end RCMetaR

def main : IO Unit := RCMetaR.fixtures
