"""Deterministic second opinion on possible side effects.

The case brief says a missed side effect is worse than a false alarm. A small
local model is not stable enough to carry that rule alone: in the first full
run the same sentence ("Von Gastrelle hatte ich tagelang Verstopfung") was
flagged for five comment IDs and missed for two, because the surrounding
filler words differed.

This module adds a rule-based screen that is unaffected by filler words. It
runs next to the model, never instead of it:

    final_flag = model_flag OR screen_flag

Two consequences follow, and both are deliberate:

  * The screen can only ADD review items. It can never clear a flag the model
    set, so adding it cannot cause a miss.
  * The negation list below only limits what the screen ADDS. A negated
    comment that the model flagged anyway stays flagged.
"""
import re

# --- Symptom vocabulary -----------------------------------------------------
# German and English wording seen in campaign comments, including colloquial
# and third-person reports. Matching is on word stems, so "schwindelig",
# "schwindlig" and "Schwindel" all hit the same entry.
SYMPTOM_TERMS = (
    # nausea / stomach / digestion
    r"übel\w*", r"ubel\w*", r"nausea\w*", r"nauseous", r"erbrech\w*", r"vomit\w*",
    r"verstopfung", r"verstopft", r"constipat\w*",
    r"durchfall", r"diarrh\w*",
    r"magenschmerz\w*", r"bauchschmerz\w*", r"magenkrämpf\w*", r"stomach (?:ache|pain|cramp\w*)",
    r"krämpfe", r"cramps",
    r"blähung\w*", r"bloated", r"bloating",
    r"nicht richtig auf(?:s| das| dem) klo", r"seltener auf(?:s| das) klo",
    # head / nervous system
    r"schwindel\w*", r"schwindlig", r"schwindelig", r"dizz\w*",
    r"benommen\w*", r"grogg\w*", r"drowsy", r"drowsiness",
    r"verwirrt\w*", r"verwirrung", r"confus\w*",
    r"kopfschmerz\w*", r"headache\w*", r"migräne", r"migraine\w*",
    r"zitter\w*", r"trembl\w*", r"shaking",
    r"taub(?:heit)?\b", r"numb\b", r"numbness",
    r"kribbel\w*", r"kribbelt", r"tingl\w*",
    r"ohnmacht\w*", r"faint\w*",
    # skin
    r"ausschlag", r"rash\w*", r"hautausschlag",
    r"nesselsucht", r"hives",
    r"gerötet", r"rötung\w*", r"redness", r"redder", r"got red", r"turned red",
    r"geschwollen", r"schwellung\w*", r"swollen", r"swelling",
    r"bläschen", r"blister\w*",
    r"brennt\w*", r"brennen", r"gebrannt", r"burn(?:s|ed|ing)?\b",
    r"dünner", r"duenner", r"thinner", r"ausgedünnt",
    r"schält", r"peeling",
    r"allergisch\w*", r"allergic", r"allergie", r"allergy",
    # heart / breathing
    r"herzrasen", r"herzklopfen", r"palpitation\w*", r"racing heart",
    r"atemnot", r"short(?:ness)? of breath",
    # mouth / sleep / general
    r"trockene\w* mund", r"mundtrocken\w*", r"dry mouth",
    r"schlaflos\w*", r"insomnia",
    r"müde", r"müdigkeit", r"tired", r"fatigue", r"erschöpft", r"exhausted",
    r"schlecht geworden", r"got sick",
    # "felt sick", "felt a bit sick", "was feeling slightly unwell"
    r"(?:felt|feel|was feeling|feeling)\s+(?:a bit\s+|a little\s+|slightly\s+|quite\s+|"
    r"very\s+|really\s+|super\s+|kind of\s+)?(?:sick|unwell|nauseous|dizzy|groggy|awful|terrible)",
    # "mir war danach etwas übel" is covered by the übel\w* entry above
    r"unwohl", r"unwell",
    r"herzrhythmus", r"blutdruck",
)

# --- Negation ---------------------------------------------------------------
# Wording that reports the ABSENCE of a reaction. These comments mention a
# symptom word only to say it did not happen, so the screen does not add them.
# The model's own judgement is untouched either way.
NEGATION_PHRASES = (
    r"keine nebenwirkung\w*", r"null nebenwirkung\w*", r"ohne nebenwirkung\w*",
    r"no side effects?", r"without side effects?",
    r"keine magenprobleme", r"no stomach problems",
    r"keine probleme", r"no problems",
    r"nicht reagiert", r"keine reaktion", r"no reaction", r"didn't react",
    r"nichts davon", r"nothing like that", r"nichts dergleichen",
    r"nicht müde", r"not even tired", r"nicht schwindelig", r"not dizzy",
    r"gut vertragen", r"vertrage (?:es|das|sie) gut", r"tolerated (?:it )?well",
)

# A symptom named inside a fear or worry frame has not happened yet.
WORRY_FRAMES = (
    r"angst vor", r"befürchtet", r"befürchtung",
    r"was worried about", r"worried about", r"afraid of",
)

SYMPTOM_RE = re.compile(r"(?<!\w)(?:" + "|".join(SYMPTOM_TERMS) + r")", re.IGNORECASE)
NEGATION_RE = re.compile(r"(?:" + "|".join(NEGATION_PHRASES) + r")", re.IGNORECASE)
WORRY_RE = re.compile(r"(?:" + "|".join(WORRY_FRAMES) + r")", re.IGNORECASE)

SCREEN_REASON = (
    "Keyword screen: the comment names a possible bodily reaction "
    "({terms}) with no statement that it did not occur."
)


def screen_text(text):
    """Return (flag, reason). flag is True when this text should be reviewed.

    Called for every comment, whatever the model decided. The caller ORs this
    flag with the model's flag; it never overrides a model flag.
    """
    if not text or not text.strip():
        return False, None

    normalized = " ".join(text.split())
    matches = SYMPTOM_RE.findall(normalized)
    if not matches:
        return False, None
    if NEGATION_RE.search(normalized) or WORRY_RE.search(normalized):
        return False, None

    terms = sorted({match.lower() for match in matches})
    return True, SCREEN_REASON.format(terms=", ".join(terms[:3]))
