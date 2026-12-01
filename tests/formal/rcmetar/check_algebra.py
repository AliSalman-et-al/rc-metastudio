# SPDX-License-Identifier: GPL-3.0-or-later
"""Check Lean theorems and compare their fixtures with the Python implementation."""

from argparse import ArgumentParser
from fractions import Fraction
import math
import os
from pathlib import Path
from statistics import NormalDist
import subprocess
import sys
from types import ModuleType

from rc_metastudio.analysis.catalog import CONTINUOUS, EVENT_RATES
from rc_metastudio.domain_ids import ArmId, SheetId
from rc_metastudio.project.model import Arm, Sheet
from rc_metastudio.project import study
from rc_metastudio import ratio_data


FORMAL = Path(__file__).resolve().parent
ARMS = (ArmId("intervention"), ArmId("control"))
NAMES = ("Intervention", "Control")


def number(value: str) -> float | None:
    return None if value == "-" else float(Fraction(value))


def require_number(value: str) -> float:
    result = number(value)
    assert result is not None, value
    return result


def compare(case: str, actual: float | None, expected: float | None) -> None:
    if actual is None or expected is None:
        assert actual is expected, (case, actual, expected)
    else:
        assert math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12), (case, actual, expected)


def sheet(family: int) -> Sheet:
    return Sheet(
        SheetId("sheet"), "Outcome", family,
        arms=[Arm(identity, name) for identity, name in zip(ARMS, NAMES, strict=True)],
    )


def check_reversal(row: list[str], ratio: ModuleType, studies: ModuleType) -> None:
    scale = "ratio" if row[0] == "true" else "log"
    lo, centre, hi, expected_lo, expected_centre, expected_hi = map(number, row[1:])
    record = ratio.RatioInput(
        lower=lo, estimate=centre, upper=hi, se=.25, scale=scale, confidence=90.0,
        source="reported", unit="person-months",
    )
    record.validate()
    unit = studies.AnalysisUnit(sheet(EVENT_RATES))
    unit.set_ratio_input(NAMES, record)
    reversed_input = unit.ratio_input(reversed(NAMES))
    case = f"ratio reversal {row[:4]}"
    for actual, expected in (
        (reversed_input.lower, expected_lo),
        (reversed_input.estimate, expected_centre),
        (reversed_input.upper, expected_hi),
    ):
        compare(case, actual, expected)
    reversed_input.validate()
    assert (reversed_input.se, reversed_input.scale, reversed_input.confidence,
            reversed_input.source, reversed_input.unit) == (.25, scale, 90.0, "reported", "person-months")
    restored = reversed_input.reversed()
    for actual, expected in ((restored.lower, lo), (restored.estimate, centre), (restored.upper, hi)):
        compare(case, actual, expected)


def check_wald(row: list[str], studies: ModuleType) -> None:
    lo, centre, hi, explicit = map(number, row[:4])
    source, output = map(require_number, row[4:6])
    expected_se, expected_low, expected_high = map(number, row[6:])
    owner = sheet(CONTINUOUS)
    unit = studies.AnalysisUnit(owner)
    owner.settings["confidence_level"] = (2 * NormalDist().cdf(source) - 1) * 100
    unit.set_effect("MD", ARMS, centre)
    if lo is not None:
        unit.set_lower("MD", ARMS, lo)
    if hi is not None:
        unit.set_upper("MD", ARMS, hi)
    if explicit is not None:
        unit.set_effect_for_source("entered", "MD", ARMS, centre, lo, hi, explicit)
    owner.settings["confidence_level"] = (2 * NormalDist().cdf(output) - 1) * 100
    case = f"Wald {row[:6]}"
    compare(f"{case} SE", unit.get_se("entered", "MD", ARMS, output), expected_se)
    compare(f"{case} lower", unit.get_lower_for_source("entered", "MD", ARMS, output), expected_low)
    compare(f"{case} upper", unit.get_upper_for_source("entered", "MD", ARMS, output), expected_high)
    if explicit is None:
        unit.set_derived_effect_preview("MD", ARMS, 10.0, 9.0, 12.0, source)
        unit.set_derived_effect_preview("MD", ARMS, centre, lo, hi, source)
        preview = unit.get_effect_for_source("derived_preview", "MD", ARMS)
        compare(f"{case} preview estimate", preview.estimate, centre)
        compare(f"{case} preview lower", preview.lower, lo)
        compare(f"{case} preview upper", preview.upper, hi)
        compare(f"{case} stored preview SE", preview.standard_error, expected_se)
        compare(f"{case} preview SE", unit.get_se("derived_preview", "MD", ARMS, output), expected_se)


def check(fixtures: list[list[str]], ratio: ModuleType = ratio_data, studies: ModuleType = study) -> None:
    for kind, *row in fixtures:
        if kind == "reverse":
            check_reversal(row, ratio, studies)
        elif kind == "wald":
            check_wald(row, studies)
        else:
            raise ValueError(f"Unrecognized Lean fixture {kind}")


def mutated_module(original: ModuleType, before: str, after: str) -> ModuleType:
    assert original.__file__ is not None
    source = Path(original.__file__).read_text(encoding="utf-8")
    assert source.count(before) == 1, before
    mutant = ModuleType(f"{original.__name__}_mutant")
    sys.modules[mutant.__name__] = mutant
    try:
        exec(compile(source.replace(before, after, 1), original.__file__, "exec"), vars(mutant))
    finally:
        del sys.modules[mutant.__name__]
    return mutant


def check_mutations(fixtures: list[list[str]]) -> None:
    for label, original, before, after, failure in (
        ("keep the original bounds", ratio_data, "lower=invert(self.upper), upper=invert(self.lower)",
         "lower=invert(self.lower), upper=invert(self.upper)", "ratio reversal"),
        ("keep the log sign", ratio_data, 'return -value if self.scale == "log"',
         'return value if self.scale == "log"', "ratio reversal"),
        ("use output confidence for SE", study,
         'confidence_multiplier = entry.get("source_multiplier", confidence_multiplier)',
         "confidence_multiplier = confidence_multiplier", "Wald"),
        ("discard the supplied SE", study, "if standard_error is not None:\n            return standard_error",
         "if False:\n            return standard_error", "Wald"),
    ):
        mutant = mutated_module(original, before, after)
        try:
            check(fixtures, mutant if original is ratio_data else ratio_data,
                  mutant if original is study else study)
        except AssertionError as error:
            case = error.args[0] if error.args else None
            assert isinstance(case, tuple) and str(case[0]).startswith(failure), (label, error)
            print(f"Rejected mutation {label} — {error}")
        else:
            raise AssertionError(f"Mutation passed: {label}")
    check(fixtures)


def main() -> None:
    if not __debug__:
        raise RuntimeError("Run the conformance check with Python assertions enabled.")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mutations", action="store_true")
    args = parser.parse_args()
    lean = os.environ.get("RCMS_LEAN", "lean")
    if Path(lean).is_file():
        lean = str(Path(lean).resolve())
    pin = (FORMAL / "lean-toolchain").read_text(encoding="utf-8").strip().rsplit(":v", 1)[1]
    version = subprocess.check_output([lean, "--version"], cwd=FORMAL, text=True).strip()
    assert version.startswith(f"Lean (version {pin},"), version
    print(version)
    output = subprocess.check_output([lean, "--run", "Algebra.lean"], cwd=FORMAL, text=True)
    fixtures = [line.split("\t") for line in output.splitlines()]
    assert len(fixtures) == 176, len(fixtures)
    check(fixtures)
    if args.mutations:
        check_mutations(fixtures)
    print(f"Lean proofs and {len(fixtures)} RCMS algebra fixtures passed on Python {sys.version.split()[0]}.")


if __name__ == "__main__":
    main()
