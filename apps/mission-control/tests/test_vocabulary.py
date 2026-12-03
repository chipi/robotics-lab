"""One vocabulary across the seam (RFC-0033 §4): the goal kinds and guardrail names Mission Control plans with (libs/missions, standard
library only, so it keeps its own copies) are the navigator contract's (runfile.navcontract), the names the runner and the
navigators check against. A name added on one side only would be planned and then refused, or checked by no one.
Run: cd apps/mission-control && uv run python tests/test_vocabulary.py"""

from common import check, finish

from missions import goals, guardrails
from runfile import navcontract

check("Mission Control's goal kinds are the contract's", goals.KINDS == navcontract.GOAL_KINDS,
      (goals.KINDS, navcontract.GOAL_KINDS))
check("Mission Control's guardrail names are the contract's", guardrails.NAMES == navcontract.GUARDRAILS,
      (guardrails.NAMES, navcontract.GUARDRAILS))
check("every guardrail evaluated by the truth is a contract guardrail", set(navcontract.TRUTH_GUARDRAILS) <= set(navcontract.GUARDRAILS),
      navcontract.TRUTH_GUARDRAILS)
check("every alias names a contract guardrail", set(guardrails.ALIASES.values()) <= set(navcontract.GUARDRAILS), guardrails.ALIASES)
finish("VOCABULARY")
