"""The error budget's measured terms (RFC-0034 section 3.1, step 1): `error_budget.terms` holds one record per term, {value, stat, n,
procedure, measured, why}, in the base or a variant, each whole; a variant's term replaces the base's; profile_version 2, with the
migration of version 1's flat block (a number per term, one `measured` and `why` for all). A small profile of its own.
Run: cd libs/runfile && uv run python tests/test_profile_terms.py"""

import copy

from helpers import Checks, small_profile
from runfile import profile as P
from runfile.profile import FormatError, Profile, checksum, merge_variant, upgrade, validate_profile

check = Checks("PROFILE TERMS")

FIELDS = ("value", "stat", "n", "procedure", "measured", "why")


def term(value, stat="p95 over runs; n runs", n=12, procedure="clearance", measured="2026-12-03, a test batch", why="a door's margin"):
    return {"value": value, "stat": stat, "n": n, "procedure": procedure, "measured": measured, "why": why}


def with_terms(base=None, sim=None, real=None) -> dict:
    p = small_profile()
    p["profile_version"] = 2
    if base is not None:
        p["error_budget"] = {"terms": base}
    for name, t in (("sim", sim), ("real", real)):
        if t is not None:
            p["variants"][name] = {"error_budget": {"terms": t}}
    return p


def refused(raw, *parts):
    try:
        validate_profile(raw)
    except FormatError as e:
        return all(x in str(e) for x in parts), str(e)
    return False, "accepted"


check("the reader is at profile_version 2", P.PROFILE_VERSION == 2, P.PROFILE_VERSION)

# ---- the base and both variants ------------------------------------------------------------------------------------------------
whole = with_terms(base={"plan_loss_m": term(0.2, n=5)},
                   sim={"plan_loss_m": term(0.113, n=192), "min_passage_width_m": term(0.46, stat="derived: 2 x (reach + plan loss)",
                                                                                         n=None, procedure=None)},
                   real={"rotation_drift_m": term(None, stat=None, n=None, procedure="rotation_drift", measured="not measured")})
check("terms in the base and in both variants validate", validate_profile(copy.deepcopy(whole)) is not None)
sim = Profile(merge_variant(validate_profile(copy.deepcopy(whole)), "sim"), "sim")
check("a term reads by attribute and by its dotted path", sim.error_budget.terms.plan_loss_m.value == 0.113
      and sim.get("error_budget.terms.min_passage_width_m.value") == 0.46)
check("a variant's term replaces the base's whole (its stat and n, not the base's under the variant's value)",
      sim.error_budget.terms.plan_loss_m.data == term(0.113, n=192), sim.error_budget.terms.plan_loss_m.data)
real = Profile(merge_variant(validate_profile(copy.deepcopy(whole)), "real"), "real")
check("a variant with no term of that name keeps the base's; a not-measured term is null with its record",
      real.error_budget.terms.plan_loss_m.value == 0.2 and real.get("error_budget.terms.rotation_drift_m.value", 1) is None
      and real.error_budget.terms.rotation_drift_m.procedure == "rotation_drift")

# ---- each term whole, in the base and in a variant --------------------------------------------------------------------------------
for field in FIELDS:
    t = term(0.113)
    del t[field]
    check(f"must fail: a variant's term without `{field}` is refused, named",
          *refused(with_terms(sim={"plan_loss_m": t}), "variants.sim", "error_budget.terms.plan_loss_m", field))
    t = term(0.2)
    del t[field]
    check(f"must fail: a base term without `{field}` is refused, named",
          *refused(with_terms(base={"plan_loss_m": t}), "profile.error_budget.terms.plan_loss_m", field))
nulled = term(None, stat=None, n=None, procedure=None)
del nulled["why"]
check("must fail: a null term without `why` is refused too", *refused(with_terms(sim={"rotation_drift_m": nulled}), "rotation_drift_m", "why"))
partial = {"value": 0.15, "measured": "2026-12-04, again", "why": "re-measured"}
check("must fail: a variant's term that changes only its value over a whole base term is refused (it would keep the base's stat and n)",
      *refused(with_terms(base={"plan_loss_m": term(0.2, n=5)}, sim={"plan_loss_m": partial}), "variants.sim", "plan_loss_m", "stat"))

# ---- each field by its kind --------------------------------------------------------------------------------------------------------
for name, t, part in (("a value that is not a number", term("wide"), "value"), ("a value that is true", term(True), "value"),
                      ("a count that is not whole", term(0.1, n=1.5), ".n"), ("a count of 0", term(0.1, n=0), ".n"),
                      ("an empty stat", term(0.1, stat=""), "stat"), ("a procedure that is a number", term(0.1, procedure=3), "procedure"),
                      ("an empty measured", term(0.1, measured=""), "measured")):
    check(f"must fail: {name} is refused", *refused(with_terms(sim={"plan_loss_m": t}), "plan_loss_m", part))
check("must fail: an unknown field in a term is refused", *refused(with_terms(sim={"plan_loss_m": {**term(0.1), "unit": "m"}}),
                                                                   "plan_loss_m", "unknown fields", "unit"))
check("must fail: an unknown term is refused", *refused(with_terms(sim={"plan_loss_mm": term(0.1)}), "terms", "unknown fields", "plan_loss_mm"))
check("must fail: a term that is a bare number (version 1's shape) is refused under version 2",
      *refused(with_terms(sim={"plan_loss_m": 0.113}), "plan_loss_m", "must be an object"))
check("must fail: the terms block carries no `measured` or `why` of its own (each term has its own)",
      *refused(with_terms(sim={"plan_loss_m": term(0.1), "measured": "2026-12-03", "why": "one for all"}), "terms", "measured",
               "each term carries its own"))
check("must fail: a null `measured` is refused (never null, unlike the four fields)",
      *refused(with_terms(sim={"plan_loss_m": term(0.1, measured=None)}), "plan_loss_m.measured", "non-empty string"))
unchecked = with_terms(base={"plan_loss_m": term(0.2, n=5)}, sim={"plan_loss_m": {"value": 0.15}})
check("must fail: merging a variant replaces the base's term even unvalidated (a profile about to be saved is merged before it is checked)",
      merge_variant(unchecked, "sim")["error_budget"]["terms"]["plan_loss_m"] == {"value": 0.15},
      merge_variant(unchecked, "sim")["error_budget"]["terms"]["plan_loss_m"])
check("every term the RFC names is known: the floor, the three measured, the two not measured",
      validate_profile(with_terms(sim={k: term(0.1) for k in ("min_passage_width_m", "plan_loss_m", "normal_error_m", "cross_track_m",
                                                               "map_discretization_m", "rotation_drift_m")})) is not None)

# ---- version 1's flat block, migrated -------------------------------------------------------------------------------------------
V1 = small_profile()
V1["variants"]["sim"] = {"error_budget": {"terms": {"min_passage_width_m": 0.46, "plan_loss_m": 0.113, "measured": "2026-12-03, the sweep",
                                                    "why": "the floor"}}}
stored = copy.deepcopy(V1)
before = checksum(copy.deepcopy(V1))
up = validate_profile(V1)
terms = up["variants"]["sim"]["error_budget"]["terms"]
check("a version-1 profile with the flat block is read as version 2, each number a term with the block's measured and why",
      up["profile_version"] == 2 and terms == {
          "min_passage_width_m": {"value": 0.46, "stat": None, "n": None, "procedure": None, "measured": "2026-12-03, the sweep", "why": "the floor"},
          "plan_loss_m": {"value": 0.113, "stat": None, "n": None, "procedure": None, "measured": "2026-12-03, the sweep", "why": "the floor"}},
      terms)
check("the migration works on a copy: the stored version-1 profile is untouched", V1 == stored)
check("must fail: the migrated profile keeps the stored file's checksum (the operator's decision b)",
      checksum(copy.deepcopy(V1)) == before and checksum(up) != before, (before, checksum(up)))
check("the migrated floor reads as a term", Profile(merge_variant(up, "sim"), "sim").error_budget.terms.min_passage_width_m.value == 0.46)
bare = small_profile()
bare["error_budget"] = {"terms": {"plan_loss_m": 0.2}}
migrated = upgrade(bare)["error_budget"]["terms"]["plan_loss_m"]
check("a version-1 term block with no measured or why migrates, its terms saying so (read, never refused)",
      migrated["value"] == 0.2 and "profile_version 1" in migrated["measured"] and "profile_version 1" in migrated["why"], migrated)
plain = small_profile()
check("a version-1 profile with no terms is read as version 2, nothing else changed",
      {k: v for k, v in upgrade(plain).items() if k != "profile_version"} == {k: v for k, v in small_profile().items() if k != "profile_version"}
      and upgrade(plain)["profile_version"] == 2)

# the fields agree with each other (RFC-0034 section 3.1): not measured has no count and no statistic; derived has no count and no procedure
check("must fail: a term not measured (value null) with a count is refused",
      *refused(with_terms(sim={"rotation_drift_m": term(None, stat=None, n=5, procedure="rotation_drift")}), "rotation_drift_m", "not measured"))
check("must fail: a term not measured with a statistic is refused",
      *refused(with_terms(sim={"rotation_drift_m": term(None, n=None, procedure="rotation_drift")}), "rotation_drift_m", "not measured"))
check("must fail: a derived term with a count is refused",
      *refused(with_terms(sim={"min_passage_width_m": term(0.46, stat="derived: 2 x reach", n=3, procedure=None)}), "derived"))
check("must fail: a derived term with a procedure is refused",
      *refused(with_terms(sim={"min_passage_width_m": term(0.46, stat="derived: 2 x reach", n=None)}), "derived"))
check("a not-measured term may name the procedure that will measure it; a derived one with neither is valid",
      validate_profile(with_terms(sim={"rotation_drift_m": term(None, stat=None, n=None, procedure="rotation_drift"),
                                       "min_passage_width_m": term(0.46, stat="derived: 2 x reach", n=None, procedure=None)})) is not None)
check("a migrated term (a value, no statistic, no count) stays valid", validate_profile(with_terms(sim={"plan_loss_m": term(0.1, stat=None, n=None,
                                                                                                                              procedure=None)})) is not None)
check("must fail: a measured value of 0 or below is a number (RFC-0034 3.1: a number or null), not refused",
      validate_profile(with_terms(sim={"normal_error_m": term(-0.01), "map_discretization_m": term(0.0)})) is not None)
check("a value that is not a number is still refused", *refused(with_terms(sim={"plan_loss_m": term("0.1")}), "plan_loss_m.value"))

check.done()
