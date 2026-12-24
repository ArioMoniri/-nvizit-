"""The booth's replies to what is not an answer (owner decisions 98 and 99): a related side question, an
off-topic remark, a restated complaint and "why are you asking?".

All of it is deterministic and reads only the patient's words; nothing here records an answer, sets or
clears red, or gives medical content. A side question ("bu ciddi mi?", "ilacımı içebilir miyim?", "doktor
ne zaman bakacak?") gets one signed line that guides the patient to the doctor (or, for the queue, to the
staff) and the booth asks its question again; the pod may let the model vary that line within the same
intent, and :func:`check_side_reply` refuses any variation that answers the substance (a severity, a
medicine, a waiting time, a diagnosis), reassures, advises or runs long.

* :func:`side_question`: the topic of a side question (``doctor``, ``medicine``, ``wait``) or None;
* :func:`off_topic`: a remark about something else entirely ("Fenerbahçe maçı", "çay var mı");
* :func:`restated`: "karnım ağrıyor dedim zaten": the complaint said again, no answer;
* :func:`why_section`: the signed reason's section for "why are you asking?" when the item has none;
* :func:`side_phrase`: the signed line for a topic, varied by how many side replies came before;
* :func:`clarify`: "ne soruyorsun?", "anlamadım", "tekrar eder misin": the patient asks what the question
  is. Topic ``clarify``: the booth asks the same question again in plain words (its help text), never a
  side line, never a note for the doctor and never a patient question in the record.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from .understand import tokens

__all__ = [
    "LINES_TR",
    "OFF_TOPIC_PHRASE",
    "VELA_PHRASES",
    "RESTATE_PHRASE",
    "SIDE_MAX_CHARS",
    "SIDE_RETURN_PHRASE",
    "SIDE_MAX_WORDS",
    "SIDE_REASONS",
    "SIDE_TOPICS",
    "SIDE_VERSION",
    "WHY_SECTIONS",
    "CLARIFY_TOPIC",
    "asks_why",
    "check_side_reply",
    "clarify",
    "fold",
    "off_topic",
    "question_back",
    "restated",
    "side_phrase",
    "side_question",
    "topic_phrases",
    "why_section",
]

SIDE_VERSION = "side-reply-guard.v1"
SIDE_TOPICS = ("doctor", "medicine", "wait")
SIDE_MAX_CHARS = 110
SIDE_MAX_WORDS = 18
#: Signed lines by topic (``content/phrases``, owner decision 99); a model variation falls back to them.
_SIDE_PHRASES = {
    "doctor": ("side_reply_1", "side_reply_2", "side_reply_3"),
    "medicine": ("side_reply_2", "side_reply_3", "side_reply_1"),
    "wait": ("side_reply_wait",),
}
#: The Turkish wording of the booth's dialogue lines (owner decision 99: guide to the doctor, never
#: answer), signed by the clinician role (owner decision 105; content/phrases, same ids). Mirrored in
#: apps/patient-web/src/i18n (``dialogue``) with its translations; the pod's model
#: sees the side lines as the wording it may vary; ``_onvizit.side_replies`` records the said line.
LINES_TR = {
    "side_reply_1": (
        "Çok yerinde bir soru; bunu doktorunuz size en doğru şekilde anlatacak, ben notunu aldım."
    ),
    "side_reply_2": "Bu sorunuzun en doğru cevabını doktorunuz verecek; ben not ettim.",
    "side_reply_3": "Sorunuzu anlıyorum, doktorunuz bunu sizinle konuşacak; ben not ettim.",
    "side_reply_wait": "Sıranızla ilgili bilgiyi görevli arkadaşlarımız verecek; ben sorunuzu not aldım.",
    "side_return": "Şimdi sorumuza dönelim.",
    "off_topic_redirect": "Sizi dinlemek güzel; şimdi sağlığınızla ilgili sorularımıza dönelim.",
    "restate_ack": "Evet, bunu not aldım; şimdi biraz daha ayrıntı soruyorum.",
    "why_safety": "Bu soruyu, gözden kaçmaması gereken önemli bir durumu atlamamak için soruyoruz.",
    "why_details": "Şikâyetinizin ayrıntıları, doktorunuzun durumunuzu daha iyi anlamasına yardım eder.",
    "why_history": (
        "Geçmiş sağlık bilgileriniz, doktorunuzun size doğru ve güvenli bakabilmesi için önemlidir."
    ),
    "why_medicines": "Kullandığınız ilaçları bilmek, doktorunuzun size güvenle bakabilmesi için önemlidir.",
    # Owner decision 105: asked once by Vela when a denial contradicts the patient's own earlier yes.
    "premise_confirm": "Daha önce {label} olduğunu söylemiştiniz; şu an {label} yok mu?",
    "premise_confirm_headache": "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?",
}
OFF_TOPIC_PHRASE = "off_topic_redirect"
SIDE_RETURN_PHRASE = "side_return"
RESTATE_PHRASE = "restate_ack"
#: Owner decisions 103-105: the lines written for Vela, the off-screen voice (the side replies, the
#: off-topic redirect, the check of an earlier yes). They are never rendered as the host's cloud clips:
#: a clip of them is Vela's, made on the pod (``provider: on_prem``), else they are spoken live.
VELA_PHRASES = frozenset(
    {p for ids in _SIDE_PHRASES.values() for p in ids}
    | {OFF_TOPIC_PHRASE, "premise_confirm", "premise_confirm_headache"}
)
#: Pack section → the signed reason of "why are you asking?" for an item with no ``why_tr`` of its own.
WHY_SECTIONS = {
    "warning_signs": "safety",
    "abrupt": "safety",
    "complaint": "details",
    "details": "details",
    "pain": "details",
    "history": "history",
    "medications": "medicines",
}

# --------------------------------------------------------------------------- clarification requests

#: Owner test 3f.2e: «ne soruyorsun?» at the allergies question was answered as a note for the doctor.
#: A request to explain or repeat the question is topic ``clarify``: the booth re-asks the same question in
#: plain words (``intent`` ``not_understood``), nothing is forwarded or recorded as the patient's question.
CLARIFY_TOPIC = "clarify"
# Folded phrases (``understand.tokens``: ç ğ ı ö ş ü folded, Arabic hamza folded): found anywhere in a
# short reply (at most ``_CLARIFY_MAX_WORDS`` words), so "pardon ne soruyorsunuz acaba" is caught too.
_CLARIFY_PHRASES = tuple(
    tuple(tokens(p))
    for p in (
        # Turkish
        "ne soruyorsun",
        "ne soruyorsunuz",
        "ne soruyosun",
        "ne soruyonuz",
        "neyi soruyorsun",
        "neyi soruyorsunuz",
        "neyi soruyosun",
        "ne sordun",
        "ne sordunuz",
        "ne diyorsun",
        "ne diyorsunuz",
        "ne diyosun",
        "ne dedin",
        "ne dediniz",
        "soru ne",
        "soru neydi",
        "soruyu anlamadim",
        "anlamadim",
        "anlayamadim",
        "anlamiyorum",
        "ne demek",
        "ne demektir",
        "ne demek istiyorsunuz",
        "nasil yani",
        "tekrar eder misin",
        "tekrar eder misiniz",
        "tekrar sor",
        "tekrar sorar misiniz",
        "bir daha sor",
        "bir daha sorar misiniz",
        "bir daha soyler misiniz",
        "hangisi ne",
        # English
        "what are you asking",
        "what do you mean",
        "what was the question",
        "what is the question",
        "i dont understand",
        "i do not understand",
        "didnt understand",
        "can you repeat",
        "could you repeat",
        "say that again",
        # Russian
        "что вы спрашиваете",
        "что ты спрашиваешь",
        "о чем вы",
        "не понял",
        "не поняла",
        "не понимаю",
        "что значит",
        "что это значит",
        "повторите",
        "какой вопрос",
        # Arabic
        "ماذا تسال",
        "ما السوال",
        "لم افهم",
        "لا افهم",
        "ماذا تقصد",
        "ما المقصود",
        "اعد السوال",
    )
)
#: A bare "hangi?" / "hangisi?" / "ne?" is a clarification only as (nearly) the whole reply: "hangi
#: taraf bilmiyorum" or "ne zaman" are answers or side questions.
_CLARIFY_ALONE = frozenset({"hangi", "hangisi", "hangisini", "ne", "neyi", "efendim", "what", "что", "ماذا"})
_CLARIFY_MAX_WORDS = 7
_CLARIFY_FILLER = frozenset(
    "istiyorsunuz istiyorsun istiyosun istiyosunuz "
    "acaba pardon efendim hocam abla abi soru soruyu sorunuzu bu bunu su sunu o onu sey seyi yani tam "
    "biraz bir bi ben beni sizi seni hic tekrar daha lutfen please sorry sir the question this that "
    "простите извините пожалуйста вопрос عفوا من فضلك".split()
)


def clarify(text: str) -> bool:
    """The patient asks what the question is ("ne soruyorsun?", "anlamadım", "ne demek", "tekrar eder
    misin", "nasıl yani", "hangi?", en/ru/ar): topic ``clarify``. A "why" ("neden soruyorsunuz") is
    :func:`asks_why`, never this; a long reply is read as an answer."""
    words = [w for w in tokens(text) if w != "?"]
    if not words or len(words) > _CLARIFY_MAX_WORDS or asks_why(text):
        return False
    if len(words) <= 2 and words[0] in _CLARIFY_ALONE and all(w in _CLARIFY_ALONE | {"acaba"} for w in words):
        return True
    # C-MED gate (3f.2e): a clarify phrase beside a symptom or an answer ("anlamadım ama göğsüm ağrıyor",
    # "ne demek, nefesim daralıyor", "hangi? sağ kolum uyuşuyor") is read as usual (reader, red flags):
    # every word outside the clarify phrases must be a filler.
    covered = [False] * len(words)
    for p in _CLARIFY_PHRASES:
        for i in range(len(words) - len(p) + 1):
            if tuple(words[i : i + len(p)]) == p:
                covered[i : i + len(p)] = [True] * len(p)
    if not any(covered):
        return False
    return all(c or w in _CLARIFY_FILLER for w, c in zip(words, covered, strict=True))


# --------------------------------------------------------------------------- side questions

_QUESTION_PARTICLE = re.compile(r"^m[iu](?:yim|yiz|sin|siniz|sun|sunuz|yum|yuz|dir|dur)?$")
# "kaç" and "nasıl" are left out: "bi kaç haftadır", "nasıl desem" are answers.
_QUESTION_WORDS = (("ne", "zaman"), ("ne", "kadar"))
# On-site round 17: "Önceki raporlarım nerede", "kim bakacak": asked of the staff ("kim bilir" asks nothing
# of a topic, so it is still no side question).
_QUESTION_WORD = frozenset({"kim", "kime", "nerede", "nerde"})
# Folded stems (``understand.tokens`` folds ç ğ ı ö ş ü). A topic needs one of its stems AND the reply
# put as a question (a "?", a question particle or a question word): "ciddi bir ağrı" is an answer.
_WAIT = (
    re.compile(r"^sira(?:m|n|niz|ma|ya|da)?\w*$"),
    re.compile(r"^bekle\w*$"),
    re.compile(r"^(?:cagir|cagri)\w*$"),
)
_WAIT_DOCTOR = re.compile(r"^(?:doktor|hekim)\w*$")
_WAIT_VERB = re.compile(r"^(?:bak|gor|gir|gel|al|muayene)\w*$")
_MEDICINE = re.compile(r"^(?:ilac|hap(?!s)|igne|surup|krem|antibiyotik|kesici)\w*$")
_MEDICINE_VERB = re.compile(r"^(?:ic|al|kullan|birak|kes|yaz|ver|devam)\w*$")
_DOCTOR = (
    re.compile(r"^ciddi\w*$"),
    re.compile(r"^tehlike\w*$"),
    re.compile(r"^kanser\w*$"),
    re.compile(r"^tumor\w*$"),
    re.compile(r"^gecer\w*$"),
    re.compile(r"^gecme\w*$"),
    re.compile(r"^iyiles\w*$"),
    re.compile(r"^ameliyat\w*$"),
    re.compile(r"^tedavi\w*$"),
    re.compile(r"^hastalig\w*$"),
    re.compile(r"^teshis\w*$"),
    re.compile(r"^tani\w*$"),
    re.compile(r"^normal\w*$"),
    re.compile(r"^olur\w*$"),
    re.compile(r"^sure[rc]\w*$"),
    re.compile(r"^kotu$"),  # "kötü bir şey mi"; never "kötüleşme"
    re.compile(r"^neyim$"),
    re.compile(r"^korkmal\w*$"),
)


def _asked(words: Sequence[str], text: str) -> bool:
    if "?" in text or any(_QUESTION_PARTICLE.match(w) or w in _QUESTION_WORD for w in words):
        return True
    return any(
        tuple(words[i : i + len(phrase)]) == phrase
        for phrase in _QUESTION_WORDS
        for i in range(len(words) - len(phrase) + 1)
    )


def side_question(text: str) -> str | None:
    """The topic of a related question the patient asks the booth instead of answering, or None.
    ``wait``: the queue or when the doctor sees them; ``medicine``: whether to take, stop or get a
    medicine; ``doctor``: severity, outcome, diagnosis, treatment or how long it lasts."""
    words = [w for w in tokens(text) if w != "?"]
    if not words or not _asked(words, text):
        return None
    if (
        any(p.match(w) for w in words for p in _WAIT)
        or (
            any(_WAIT_DOCTOR.match(w) for w in words)
            and ("zaman" in words or "kac" in words)
            and any(_WAIT_VERB.match(w) for w in words)
        )
        or ("kim" in words and any(_WAIT_VERB.match(w) for w in words))  # on-site r17: "kim bakacak?"
    ):
        return "wait"
    if any(_MEDICINE.match(w) for w in words) and any(_MEDICINE_VERB.match(w) for w in words):
        return "medicine"
    if any(p.match(w) for w in words for p in _DOCTOR):
        return "doctor"
    return None


def question_back(text: str) -> str | None:
    """On-site round 17: a question put back to the staff that no topic of :func:`side_question` names
    («Önceki raporlarım nerede, sizin sistemde yok mu?»): the reply ends in a "?" or a question particle.
    Its "yok" / "var" is never an answer: the booth says the doctor's side line (``doctor``) and asks
    again; an answer said beside it in a piece of its own is still read (``answer_part``). The caller
    asks this only when the reader did not abstain on purpose ("felç mi bu?" keeps its ``question``)."""
    words = [w for w in tokens(text) if w != "?"]
    if not words or any(w in _WHAT for w in words) or clarify(text):
        return None  # "kusmuk ne?", "o ne demek?", "what are you asking?": a clarification request
    if text.rstrip().endswith("?") or _QUESTION_PARTICLE.match(words[-1]):
        return "doctor"
    return None


#: "ne", "nedir", "neymiş": a "what is …?" about the question's own words, never a question back.
_WHAT = frozenset({"ne", "nedir", "neymis", "nedemek", "anlamadim", "anlamiyorum"})


_PIECE = re.compile(r"[^,.;!?\n]+[,.;!?\n]*")


def answer_part(text: str) -> str:
    """Sim review r25 D4: the reply without its asked pieces ("evet yanıyo, kanser mi bu yoksa?" →
    "evet yanıyo"): each piece up to a "?", "," or "." that is put as a question (``_asked``) is left out.
    Empty when every piece is asked; the caller reads what is left as an answer beside the side line."""
    kept = []
    for m in _PIECE.finditer(text):
        piece = m.group()
        words = [w for w in tokens(piece) if w != "?"]
        if words and not _asked(words, piece):
            kept.append(piece.rstrip(" ,;\n").rstrip("?"))
    return ", ".join(p.strip() for p in kept if p.strip())


_WHY = re.compile(r"^(?:neden|niye|nicin|alaka\w*|ilgisi\w*)$")


def asks_why(text: str) -> bool:
    """The reply says "why" in so many words ("neden soruyorsunuz", "ne alakası var"): a side question
    beside it ("tümör belirtisi mi, neden soruyorsunuz") is answered by the reason, not the side line."""
    return any(_WHY.match(w) for w in tokens(text))


# --------------------------------------------------------------------------- off-topic and restated

_OFF_TOPIC_WORDS = frozenset(
    "fenerbahce galatasaray besiktas trabzonspor futbol maci macta maca macin mac televizyon televizyonda "
    "wifi sifre sarj".split()
)
_OFF_TOPIC_PHRASES = (
    ("hava", "durumu"),
    ("bugun", "hava"),
    ("hava", "cok", "sicak"),
    ("hava", "cok", "soguk"),
    ("cay", "var", "mi"),
    ("kahve", "var", "mi"),
    ("tuvalet", "nerede"),
    ("dizi", "izledim"),
    ("dizi", "izliyorum"),
)


def off_topic(text: str) -> bool:
    """A remark about something else entirely ("Fenerbahçe maçı kaç kaç bitti", "çay var mı"). Narrow
    on purpose: "hava" alone is breath ("hava alamıyorum"), "dizi" is also a knee ("annemin dizi"), "film"
    an X-ray."""
    words = [w for w in tokens(text) if w != "?"]
    if any(w in _OFF_TOPIC_WORDS for w in words):
        return True
    return any(
        tuple(words[i : i + len(p)]) == p for p in _OFF_TOPIC_PHRASES for i in range(len(words) - len(p) + 1)
    )


_SAID = frozenset("dedim dedimya demistim soyledim soylemistim soyluyorum diyorum diyom zaten".split())


def restated(text: str) -> bool:
    """The patient says they already told it ("karnım ağrıyor dedim zaten"); called only when nothing
    else was read from the reply, so the booth acknowledges instead of "Sizi tam anlayamadım"."""
    return any(w in _SAID for w in tokens(text))


def why_section(section: str | None, red_flag: bool) -> str | None:
    """The section of the signed "why" reason for an item without one of its own (None: the booth's
    general line). A red flag is always ``safety``."""
    if red_flag:
        return "safety"
    return WHY_SECTIONS.get(section or "")


def topic_phrases(topic: str) -> tuple[str, ...]:
    """The signed line ids of ``topic`` (``doctor`` for an unknown one)."""
    return _SIDE_PHRASES.get(topic, _SIDE_PHRASES["doctor"])


def side_phrase(topic: str, before: int) -> str:
    """The signed line for ``topic``; ``before`` (side replies already given in this visit) varies it."""
    ids = topic_phrases(topic)
    return ids[before % len(ids)]


# --------------------------------------------------------------------------- the guard of a model variation

SIDE_REASONS = frozenset(
    {
        "empty",
        "not_one_sentence",
        "too_long",
        "not_polite_form",
        "numeral",
        "no_referral",
        "medical_content",
        "reassurance",
        "medicine",
        "waiting_time",
        "advice",
        "patient_words",
    }
)

_L = "a-zçğıöşüâîû"
_START = rf"(?<![{_L}])"


def fold(text: str) -> str:
    lowered = text.replace("I", "ı").replace("İ", "i").lower()
    return unicodedata.normalize("NFC", lowered).replace("â", "a").replace("î", "i").replace("û", "u")


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile(_START + "(?:" + "|".join(patterns) + ")", re.IGNORECASE)


# Who the line sends the patient to: the doctor, or the staff for the queue.
_REFERRAL = _any(r"doktor", r"hekim", r"görevli")
# Medical substance: a severity, an outcome, a diagnosis, a disease or a treatment.
_MEDICAL = _any(
    r"ciddi",
    r"tehlike",
    r"önemli\s+(?:bir\s+)?(?:şey|durum)\s+değil",
    r"önemsiz",
    r"basit",
    r"hafif",
    r"ağır",
    r"kötü",
    r"normal",
    r"geçer",
    r"geçecek",
    r"iyileş",
    r"düzel",
    r"ameliyat",
    r"tanı",
    r"teşhis",
    r"hastalı",
    r"kanser",
    r"tümör",
    r"enfeksiyon",
    r"migren",
    r"kriz",
    r"tedavi",
    r"belirti",
    r"muhtemel",
    r"olası",
    r"[" + _L + r"]*olabilir(?![" + _L + r"])",
    r"sanırım",
    r"bence",
    r"gibi\s+görün",
)
_REASSURANCE = _any(
    r"merak\s+etmeyin",
    r"endişe",
    r"korkmayın",
    r"korkacak",
    r"rahat\s+olun",
    r"sakin\s+olun",
    r"üzülmeyin",
    r"sorun\s+yok",
    r"bir\s+şey\s+yok",
    r"bir\s+şeyiniz\s+yok",
    r"iyi\s+olacak",
    r"geçmiş\s+olsun",
)
_MEDICINE_WORDS = _any(
    r"ilaç", r"ilac", r"hap", r"iğne", r"şurup", r"doz", r"reçete", r"krem", r"antibiyotik", r"ağrı\s*kesici"
)
_WAITING = _any(
    r"dakika",
    r"saat",
    r"birazdan",
    r"az\s+sonra",
    r"hemen",
    r"yakında",
    r"sıra(?:nız|da)\s+(?:geldi|gelecek|yakın)",
    r"çok\s+beklemeyeceksiniz",
    r"bekleme",
    r"ilk\s+sıra",
    r"önce\s+siz",
)
_ADVICE = _any(
    r"[" + _L + r"]+malısınız",
    r"[" + _L + r"]+melisiniz",
    r"(?:için|içmeyin|alın|almayın|kullanın|kullanmayın|bırakın|kesin|gidin|başvurun|yatın|dinlenin)"
    + r"(?!["
    + _L
    + r"])",
    r"[" + _L + r"]+(?:abilirsiniz|ebilirsiniz)",
    r"[" + _L + r"]+(?:mayın|meyin)(?![" + _L + r"])",
    r"öneri",
    r"tavsiye",
    r"gerek",
    r"lazım",
    r"mutlaka",
    r"acil",
)
_SEN = re.compile(rf"{_START}(?:sen|senin|sana|seni|sende|senden|seninle)(?![{_L}])", re.IGNORECASE)
# The polite form: a second-person plural ending, with a case ending after it ("sıranızla", "sorunuzu").
_SIZ = re.compile(
    rf"[{_L}](?:n[ıiuü]z|s[ıiuü]n[ıiuü]z)(?:[ıiuüae]|l[ae]|[dt][ae]n?|[ıiuü]n)?(?![{_L}])"
    rf"|{_START}(?:siz|size|sizin|sizi|sizinle)(?![{_L}])"
)
_WORD = re.compile(rf"[{_L}]+", re.IGNORECASE)


def check_side_reply(text: str, *, said: str = "") -> list[str]:
    """The reasons a model's variation of the side reply may not be said (empty: it may). Deterministic;
    the reasons are closed codes and never carry the text. ``said``: the patient's question, whose own
    words (beyond the referral and common words) the reply may not repeat back as an answer."""
    body = " ".join(text.split())
    if not body:
        return ["empty"]
    folded = fold(body)
    reasons: list[str] = []
    inner = body[:-1]
    if body.count(".") + body.count("!") > 1 or any(ch in inner for ch in "?!.\n") or body.endswith("?"):
        reasons.append("not_one_sentence")
    if len(body) > SIDE_MAX_CHARS or len(_WORD.findall(folded)) > SIDE_MAX_WORDS:
        reasons.append("too_long")
    if _SEN.search(folded) or not _SIZ.search(folded):
        reasons.append("not_polite_form")
    if any(ch.isdigit() for ch in body):
        reasons.append("numeral")
    if not _REFERRAL.search(folded):
        reasons.append("no_referral")
    if _MEDICAL.search(folded):
        reasons.append("medical_content")
    if _REASSURANCE.search(folded):
        reasons.append("reassurance")
    if _MEDICINE_WORDS.search(folded):
        reasons.append("medicine")
    if _WAITING.search(folded):
        reasons.append("waiting_time")
    if _ADVICE.search(folded):
        reasons.append("advice")
    # The same stem ("tansiyonum" → "tansiyonunuzla"): its first six letters.
    own = {w[:6] for w in _WORD.findall(fold(said)) if len(w) >= 6} - _COMMON
    if any(w[:6] in own for w in _WORD.findall(folded)):
        reasons.append("patient_words")
    return sorted(set(reasons))


#: Words a reply may share with the patient's question (the referral and the note).
_COMMON = frozenset({"doktor", "hekimi", "görevl", "sorunu", "sorusu", "şimdi"})
