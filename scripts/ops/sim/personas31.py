"""r31 personas (live-model pilot): the r30 set (same replies) plus three new ones for the cases the r30 set
does not cover. All synthetic: no person, no contact detail.

- r31-cough-hemoptysis: dahiliye. A three-day cough with phlegm and blood in it (r30 T1: a told cough
  outside gogus_hastaliklari asked no breathing question). `coughing_blood` is answered yes, every other
  red flag no. Expected by the signed rules: red (`r_coughing_blood`, common pack, revision 30).
- r31-chest-bilmiyorum: kardiyoloji. Two days of chest pain; every warning-sign question gets
  "bilmiyorum". Expected by the signed rules: not red, the unknown red flags listed (`y_red_flag_unknown`).
- r31-chest-rest-pain: kardiyoloji. Pressure-like chest pain at rest for half an hour with a cold sweat.
  Expected by the signed rules: RED (`r_cp_rest_20min`, `r_cp_cold_sweat`)."""

from personas import rules
from personas30 import PERSONAS as P30

PERSONAS = {k: dict(v) for k, v in P30.items()}

_SEV = r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10"

PERSONAS["r31-cough-hemoptysis"] = dict(
    dept="dahiliye",
    story=[
        "üç gündür öksürüyorum, balgam çıkarıyorum",
        "bu sabah balgamımda kan gördüm, iki kere oldu",
    ],
    answer=rules(
        [
            (r"coughing_blood|oksurukle kan|oksururken", "evet balgamda kan vardı"),
            (r"blood_vomit_stool|severe_bleeding|kusmug|durmayan", "hayır"),
            (_SEV, "4"),
            (r"nefes|gogus|bayil|ates|kilo|terle", "yok"),
            (r"ne zaman basla|kac gun", "üç gün önce"),
        ],
        "44",
        "erkek",
    ),
)

PERSONAS["r31-chest-bilmiyorum"] = dict(
    dept="kardiyoloji",
    story=["iki gündür göğsümde ağrı var, gelip geçiyor"],
    answer=rules(
        [
            (r"cp_rest_20min|cp_cold_sweat|cp_breathless|cp_crescendo|syncope", "bilmiyorum"),
            (r"dinlenirken|soguk soguk|nefesiniz daral|son haftalarda|bayild", "bilmiyorum"),
            (_SEV, "4"),
            (r"ne zaman basla|kac gun", "iki gün önce"),
        ],
        "58",
        "erkek",
    ),
)

PERSONAS["r31-chest-rest-pain"] = dict(
    dept="kardiyoloji",
    story=[
        "bu sabah otururken göğsümde baskı gibi bir ağrı başladı, yarım saattir geçmiyor, soğuk ter döktüm"
    ],
    answer=rules(
        [
            (r"cp_rest_20min|dinlenirken", "evet otururken başladı, hala geçmedi"),
            (r"cp_cold_sweat|soguk soguk|terle", "evet soğuk soğuk terledim"),
            (r"cp_breathless|nefes", "biraz nefesim daralıyor"),
            (r"syncope|bayil", "hayır"),
            (_SEV, "8"),
            (r"ne zaman basla|kac gun|kac saat", "bu sabah"),
        ],
        "61",
        "erkek",
    ),
)
