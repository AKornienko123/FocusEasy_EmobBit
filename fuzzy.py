"""Transparent Mamdani fuzzy controller for FocusEase.

Textbook foundations:
- Bothe & Portmann, Computing with Words (2026), ch. 2, 4, 7 and 8;
- min antecedent conjunction, max rule aggregation and centroid defuzzification.

All breakpoints, rule strengths, and clinical-free interpretations are *design
parameters*, not psychological scores or normative boundaries.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any


def clip(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def triangle(x: float, a: float, b: float, c: float) -> float:
    x = float(x)
    if x == b:
        return 1.0
    if x <= a or x >= c:
        return 0.0
    return clip((x-a)/(b-a) if x < b else (c-x)/(c-b))


def degree(x: float | None) -> dict[str, float]:
    """Overlapping LOW / MEDIUM / HIGH sets on a 0..100 descriptive scale."""
    if x is None:
        return {"low": 0.0, "medium": 0.0, "high": 0.0}
    x = max(0.0, min(100.0, float(x)))
    return {
        "low": 1.0 if x <= 20 else clip((55-x)/35),
        "medium": triangle(x, 20, 50, 80),
        "high": 1.0 if x >= 80 else clip((x-45)/35),
    }


def output_mu(label: str, y: int) -> float:
    if label == 'low':
        return 1.0 if y <= 20 else clip((50-y)/30)
    if label == 'medium':
        return triangle(y, 20, 50, 80)
    return 1.0 if y >= 80 else clip((y-50)/30)


def centroid(consequences: list[tuple[float, str]]) -> float:
    """True discretized Mamdani max-min centroid (eq. 7.11 + 8.1)."""
    if not consequences or not any(strength > 0 for strength, _ in consequences):
        return 50.0
    numerator = denominator = 0.0
    for y in range(101):
        aggregated = max(min(strength, output_mu(label, y)) for strength, label in consequences)
        numerator += y * aggregated
        denominator += aggregated
    return round(numerator / denominator, 2) if denominator else 50.0


@dataclass(frozen=True)
class Decision:
    action: str
    style: str
    scores: dict[str, float]
    specificity: float
    rule_strengths: dict[str, float]
    inputs: dict[str, Any]
    reason: str
    crisp_action: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action, "style": self.style,
            "scores": self.scores, "specificity": self.specificity,
            "rules": self.rule_strengths, "inputs": self.inputs,
            "reason": self.reason,
            "crisp_baseline": self.crisp_action,
            "note": "Degrees are fuzzy memberships, NOT probabilities or psychological ratings.",
        }


def infer(*, clarity: float | None, fit: float | None,
          information: float, stage: str, blocked: set[str] | None = None) -> Decision:
    """Rank permissible dialogue actions from imprecise user descriptions.

    Unlike a generic if/else questionnaire, multiple non-dominated IF-THEN
    rules contribute to genuinely different outputs. Strict procedural/safety
    gates are handled by the dialogue manager, not faked as fuzzy claims.

    - 'information' measures *presence of useful recorded details*, not truth.
    - 'fit' is an optional ordinal mapping of user's description confirmation.
    """
    c = degree(clarity)
    e = degree(information)
    f = degree(fit)
    rules: dict[str, float] = {}
    consequences: dict[str, list[tuple[float, str]]] = {
        "clarify": [], "resonate": [], "explore": [], "notice": []
    }
    style_rules: list[tuple[float, str]] = []

    def add(name: str, strength: float, target: str, output: str) -> None:
        strength = clip(strength)
        rules[name] = round(strength, 3)
        if strength > 0:
            consequences[target].append((strength, output))

    # Human-readable fuzzy expert rules, not diagnoses.
    add("R1: clarity LOW and description unconfirmed → clarification HIGH",
        min(c["low"], 1.0-f["high"]) if fit is not None else c["low"],
        "clarify", "high")
    add("R2: detail LOW AND clarity MEDIUM → clarification MEDIUM",
        min(e["low"], c["medium"]), "clarify", "medium")
    add("R3: fit LOW → clarification HIGH", f["low"] if fit is not None else 0,
        "clarify", "high")
    add("R4: fit MEDIUM → resonance HIGH", f["medium"] if fit is not None else 0,
        "resonate", "high")
    add("R5: fit HIGH AND clarity MEDIUM → resonance MEDIUM",
        min(f["high"], c["medium"]) if fit is not None else 0,
        "resonate", "medium")
    add("R6: fit HIGH AND detail HIGH → exploration HIGH",
        min(f["high"], e["high"]) if fit is not None else 0,
        "explore", "high")
    add("R7: clarity HIGH AND detail HIGH → exploration MEDIUM",
        min(c["high"], e["high"]), "explore", "medium")
    add("R8: detail LOW AND clarity LOW → noticing HIGH",
        min(e["low"], c["low"], 1-f["high"]) if fit is not None else min(e["low"], c["low"]), "notice", "high")
    add("R9: detail MEDIUM AND clarity MEDIUM → noticing MEDIUM",
        min(e["medium"], c["medium"]), "notice", "medium")
    # Consequence (question format) is separate from what the question seeks.
    def style_add(name: str, strength: float, label: str):
        strength = clip(strength)
        rules[name] = round(strength, 3)
        if strength:
            style_rules.append((strength, label))
    style_add("S1: clarity LOW → more examples", c["low"], "high")
    style_add("S2: detail LOW → more examples", e["low"], "high")
    style_add("S3: clarity MEDIUM → mixed questions", c["medium"], "medium")
    style_add("S4: clarity HIGH AND detail HIGH → open questions",
              min(c["high"], e["high"]), "low")

    blocked = blocked or set()
    allowed = {
        "sense": {"notice", "clarify"},
        "handle": {"clarify", "notice", "resonate"},
        "resonating": {"clarify", "resonate", "explore"},
        "asking": {"clarify", "resonate", "explore", "notice"},
    }.get(stage, {"clarify", "resonate", "explore", "notice"}) - blocked

    # Action priority combines centroid shape with actual rule activation.
    # A tiny firing strength must not outrank a strongly activated competing rule.
    scores = {target: round(centroid(parts)*max([a for a,_ in parts], default=0)/100, 3)
              if parts else 0.0 for target, parts in consequences.items()}
    # If absent, output score must be 0: centroid(weak) shouldn't act as a rule.
    # Tie-breakers are stable, not hidden heuristics.
    order = {"notice": 0, "clarify": 1, "resonate": 2, "explore": 3}
    possible = [k for k in scores if k in allowed and consequences[k]]
    action = max(possible, key=lambda k: (scores[k], -order[k])) if possible else "notice"
    specificity = centroid(style_rules)
    style = "guided" if specificity >= 62 else "open" if specificity <= 38 else "mixed"

    # Deliberately simple crisp baseline: for comparison with fuzzy decisions.
    crisp = "clarify" if (clarity is None or clarity < 50 or (fit is not None and fit < 50)) else "explore"
    if crisp not in allowed:
        crisp = "notice" if "notice" in allowed else "resonate" if "resonate" in allowed else "clarify"
    strengths_by_action = {k:max([a for a,_ in v],default=0) for k,v in consequences.items()}
    reason = (f"Selected {action} because its aggregated rule output has the highest activation-weighted Mamdani score "
              f"among the actions allowed at {stage}. "
              f"Highest rule activation: {strengths_by_action[action]:.2f}.")
    return Decision(action, style, {k:round(v,2) for k,v in scores.items()},
                    specificity, rules,
                    {"clarity":clarity, "fit":fit, "information":information,
                     "clarity_memberships":c, "fit_memberships":f,
                     "information_memberships":e, "stage":stage,
                     "allowed_actions":sorted(allowed)}, reason, crisp)


def sensor_reflection(change_ratio: float, motion_g: float | None,
                      *, movement_metric: bool = False) -> dict:
    """Fuzzy reflection gate; this is not an emotion classifier.

    For HR, EDA, and temperature, movement must be available and low enough
    before suggesting reflection. For movement itself, the measured change is
    the context, so it is evaluated without using itself as a suppression gate.
    """
    change = degree(min(100.0, max(0.0, change_ratio * 70)))
    motion = degree(min(100.0, max(0.0, motion_g / 0.18 * 100))) if motion_g is not None else None
    still = motion['low'] if motion is not None else 0.0
    suppressed = motion['high'] if motion is not None else 0.0
    rules = {
        'B1: moderate change AND low movement -> consider reflecting': round(min(change['medium'], still), 3),
        'B2: strong change AND low movement -> consider reflecting': round(min(change['high'], still), 3),
        'B3: high movement -> suppress reflection': round(suppressed, 3),
    }
    if movement_metric:
        rules['B4: movement change -> consider optional context'] = round(max(change['medium'], change['high']), 3)
        strength = rules['B4: movement change -> consider optional context']
    else:
        strength = max(rules['B1: moderate change AND low movement -> consider reflecting'],
                       rules['B2: strong change AND low movement -> consider reflecting'])
    available = movement_metric or motion is not None
    return {'offer_reflection': available and strength >= .35
            and (movement_metric or suppressed < .7),
            'strength': round(strength, 3), 'rules': rules,
            'movement_available': available,
            'change_ratio': round(change_ratio, 3)}
