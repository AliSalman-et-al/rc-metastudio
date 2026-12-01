# SPDX-FileCopyrightText: 2026 Ali Salman and RC MetaStudio contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Execute one captured sheet analysis and describe its fitted inputs."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
import math

from rc_metastudio.analysis import identity as analysis_identity, requests as analysis_adapter
from rc_metastudio.analysis.catalog import ONE_ARM_METRICS, TWO_ARM_METRICS
from rc_metastudio.analysis.request import AnalysisRequest, AnalysisValue
from rc_metastudio.analysis.study_selection import FitModel, comparison_key, fit_raw_rows, raw_data_is_complete
from rc_metastudio.project.model import Sheet, StudyRow
from rc_metastudio.results.contract import AnalysisResult, normalize_analysis_result


@dataclass(frozen=True, slots=True, eq=False)
class AnalysisSheet:
    current_sheet: Sheet
    current_effect: str
    confidence_multiplier: float
    confidence_level: float

    @classmethod
    def capture(cls, model: FitModel, confidence_level: float, *, metric: str | None = None) -> "AnalysisSheet":
        if model.current_sheet is None:
            raise ValueError("Select an outcome before preparing analysis inputs.")
        return cls(deepcopy(model.current_sheet), metric or str(model.current_effect),
                   model.confidence_multiplier, confidence_level)

    @property
    def arm_names(self) -> list[str]:
        return [arm.name for arm in self.current_sheet.arms]

    def get_current_family(self) -> str:
        return self.current_sheet.family

    def get_current_data_subtype(self) -> str | None:
        return self.current_sheet.sub_type

    def get_current_arm_key(self) -> tuple[str, ...]:
        return comparison_key(self.current_sheet, self.current_effect)

    def get_confidence_level(self) -> float:
        return self.confidence_level

    def get_studies(self) -> list[StudyRow]:
        return [row for row in self.current_sheet.rows if row.include]

    def get_current_raw_data(self) -> list[list]:
        arms = self.arm_names
        return [row.analysis_unit.get_raw_data_for_arms(arms) for row in self.get_studies()]


@dataclass(frozen=True, slots=True)
class ConfiguredAnalysis:
    model: AnalysisSheet
    requests: tuple[AnalysisRequest, ...]
    studies: tuple[StudyRow, ...]
    analysis_type: str | None
    confidence_level: float
    method: str
    metric_label: str
    model_label: str
    applied_parameters: Mapping[str, AnalysisValue]
    fits: tuple[tuple[str, str, dict], ...] = ()
    covariates: tuple[dict, ...] = ()
    fixed_effects: bool = False

    def execute(self) -> AnalysisResult:
        if self.analysis_type == "meta-regression":
            result = analysis_adapter.execute_meta_regression_request(
                self.model, self.studies, self.covariates, self.requests[0],
                self.fixed_effects, self.confidence_level,
            )
            direction = ("", "")
        else:
            request = self.requests[0]
            direction = (
                self.model.current_sheet.effect_direction_arms()
                if request.data_type != "diagnostic" and request.metric in TWO_ARM_METRICS
                else ("", "")
            )
            result = analysis_adapter.execute_analysis_requests(self.model, self.requests)
        result = normalize_analysis_result(self._with_result_identity(result))
        if all(direction) and any(
            section.plot_kind in {"forest", "cumulative_forest", "leave_one_out_forest", "subgroup_forest"}
            for section in result.sections
        ):
            return replace(result, manuscript_favours=direction)
        return result

    def _with_result_identity(self, result: AnalysisResult) -> AnalysisResult:
        model_label, fits = self.model_label, self.fits
        applied_parameters = self.applied_parameters
        moderators = [cov["name"] for cov in self.covariates]
        identity, details = analysis_identity.result_identity(
            self.model, self.analysis_type, self.metric_label,
            model_label, applied_parameters, self.confidence_level,
            moderators,
            fits=fits,
        )
        context = self._result_context(applied_parameters)
        from rc_metastudio.results.report import methods_prose
        metric = self.metric_label
        if self.model.current_effect not in {"PFT", "YUQ", "YUY"}:
            metric = metric[:1].lower() + metric[1:]
        model = self._manuscript_model_label(model_label)
        outcome = self.model.current_sheet.name
        title = f"{outcome[:1].upper() + outcome[1:]}: {model} meta-analysis ({metric})"
        methods = methods_prose(metric, model, applied_parameters,
                                applied_parameters.get("conf.level", self.confidence_level),
                                self.analysis_type, moderators, fits, result.inference_methods,
                                missing_years=any(not study.year for study in self.studies))
        correction = context.partition(". ")[2]
        if correction:
            methods += " " + correction
            details += "\n" + correction
        model_info = self._manuscript_model_info()
        contributing = result.contributing_studies
        included = len(self.studies)
        if contributing is not None and contributing < included:
            model_info[:1] = [("Studies included", str(included)), ("Studies contributing", str(contributing))]
        summary = context.split(". ")[0].rstrip(".") + "."
        if contributing is not None and contributing < included:
            summary += (f" {contributing} study contributed to the pooled estimate." if contributing == 1
                        else f" {contributing} studies contributed to the pooled estimate.")
        arms = self._manuscript_arms()
        return replace(result, identity=identity, details=details,
                       analysis_method=self.method,
                       manuscript_context=summary,
                       manuscript_title=title, manuscript_methods=methods,
                       manuscript_metric=metric, manuscript_arms=tuple(arms),
                       manuscript_model_info=tuple(model_info),
                       manuscript_comparison=self._manuscript_comparison(arms))

    @staticmethod
    def _manuscript_model_label(model_label):
        if "random" in model_label.lower():
            return "random-effects"
        if "fixed" in model_label.lower():
            return "fixed-effect"
        return model_label

    def _manuscript_comparison(self, arms):
        if self.model.current_sheet.family == "diagnostic":
            return "" if arms == ["Index test"] else "Index test: " + " / ".join(arms)
        prefix = "Arm: " if self.model.current_effect in ONE_ARM_METRICS else "Comparison: "
        return prefix + " / ".join(arms)

    def _manuscript_arms(self) -> list[str]:
        names = self.model.arm_names
        return names[:1] if self.model.current_effect in ONE_ARM_METRICS else names

    def _manuscript_raw_data(self) -> list[list]:
        return [row.analysis_unit.get_raw_data_for_arms(self.model.arm_names) for row in self.studies]

    def _manuscript_model_info(self):
        model_info = [("Studies (k)", str(len(self.studies)))]
        for name, total in self._manuscript_participants():
            label = (
                "Participants" if self.model.current_effect in ONE_ARM_METRICS else f"Participants in {name}"
            )
            model_info.append((label, f"{total:g}"))
        if self.model.current_sheet.family == "diagnostic":
            model_info.extend(self._diagnostic_participants(self._manuscript_raw_data()))
        return model_info

    def _manuscript_participants(self) -> list[tuple[str, float]]:
        if self.model.current_sheet.family not in ("binary", "continuous"):
            return []
        arms = self._manuscript_arms()
        raw = self._manuscript_raw_data()
        if not arms or not raw:
            return []
        indices = ((1, 3) if self.model.current_sheet.family == "binary" else (0, 3))[:len(arms)]
        if any(len(row) <= index or not isinstance(row[index], (int, float))
               or not math.isfinite(row[index]) for row in raw for index in indices):
            return []
        return [(name, sum(row[index] for row in raw))
                for name, index in zip(arms, indices, strict=True)]

    @staticmethod
    def _diagnostic_participants(raw):
        complete = [row for row in raw if len(row) == 4 and all(
            isinstance(v, (int, float)) and math.isfinite(v) for v in row
        )]
        return [("Participants", f"{sum(sum(row) for row in complete):g}")] if complete and len(complete) == len(raw) else []

    def _result_context(self, applied_parameters):
        included = len(self.studies)
        excluded = len(self.model.current_sheet.rows) - included
        context = f"In total, {included:,} " + ("study was included" if included == 1 else "studies were included")
        participants = self._manuscript_participants()
        if participants:
            (name, total), *others = participants
            if self.model.current_effect in ONE_ARM_METRICS:
                context += f" ({total:,g} participants)"
            else:
                context += f" ({total:,g} participants in {name}"
                context += "".join(f", {total:,g} in {name}" for name, total in others) + ")"
        if excluded:
            context += f"; {excluded:,} " + ("study was excluded" if excluded == 1 else "studies were excluded")
        context += "."
        return context + self._correction_context(applied_parameters)

    def _correction_raw_data(self):
        raw = self._manuscript_raw_data()
        if self.model.current_sheet.family == "binary":
            return fit_raw_rows(
                self.studies, raw, self.model.current_effect,
                self.model.get_current_arm_key(),
            ) or []
        return raw if all(raw_data_is_complete(row) for row in raw) else []

    def _correction_context(self, applied_parameters):
        if self.model.current_sheet.family not in ("binary", "diagnostic") or not applied_parameters.get("adjust"):
            return ""
        raw = self._correction_raw_data()
        if not raw:
            return ""
        policy = str(applied_parameters.get("correction.policy", applied_parameters.get("to", "only0")))
        zero = self._has_zero_cell(raw)
        if policy in ("none", "None") or not (zero or policy in ("all", "All studies")):
            return ""
        label = {"only0": "studies with at least one zero cell", "all": "all studies",
                 "if0all": "all studies because at least one study had a zero cell"}.get(policy, policy[:1].lower() + policy[1:])
        if self.model.current_sheet.family == "binary":
            from rc_metastudio.results.report import binary_correction_prose
            double_zero = sum(len(row) == 4 and row[0] == 0 and row[2] == 0 for row in raw)
            return " " + binary_correction_prose(
                self.method, applied_parameters['adjust'], label, double_zero,
                pool_correction=applied_parameters.get("pool.correction") == "TRUE",
            )
        return f" A continuity correction of {applied_parameters['adjust']} was applied to {label}."

    def _has_zero_cell(self, raw):
        if any(value == 0 for row in raw for value in row):
            return True
        return self.model.current_sheet.family == "binary" and any(
            row[i] == row[i + 1] for row in raw for i in range(0, len(row) - 1, 2))
