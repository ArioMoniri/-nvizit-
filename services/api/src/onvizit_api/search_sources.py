"""The searchable sources of the admin panel's global search (owner request 13), as one registry.

A source is one kind of result: where it is searched (``server``: here; ``client``: the panel's own static
texts, pages, actions, settings and endpoints, searched in the browser with the same folding), the roles that
may see it (empty: every signed-in admin), whether it touches patient data (such a search is audited), the
admin page it opens, the fields it is found by and the indexes that serve them. The panel declares the same
list per page in ``apps/ops-web/src/search/searchSources.json``; ``tests/test_admin_search.py`` fails when
the two differ, when a page declares nothing, or when a declared field has no index.

Pre-visit rows and traces are never found by free text: only by an id, an appointment id, a day, a
department, red or not red and completion. A T.C. number or a name is not a search key anywhere here.
"""

from __future__ import annotations

from dataclasses import dataclass

from onvizit_api import admin_accounts, admin_previsit, media

SERVER, CLIENT = "server", "client"
OPERATOR = ("platform_operator",)


def fold(text: str) -> str:
    """The Python twin of the SQL ``onvizit_fold`` (migration 0031) and of the panel's ``fold``."""
    return text.translate(_FOLD).lower()


_FOLD = str.maketrans("İIıŞşĞğÇçÖöÜüÂâÎîÛûÊêÉéÈèÀàÄäËëÏïÔô", "iiissggccoouuaaiiuueeeeeeaaaaeeiioo")


@dataclass(frozen=True)
class Source:
    id: str
    where: str
    roles: tuple[str, ...]
    page: str | None
    fields: tuple[str, ...]
    patient_data: bool = False
    #: Columns that only narrow what the fields found (red, completion, department of a row).
    filters: tuple[str, ...] = ()
    #: The table the server searches, and its folded text expression (the same text as the index of
    #: migration 0031, so the planner uses it). ``search_doc`` sources share the index of that table.
    table: str | None = None
    expr: str | None = None
    #: Index names the source's fields are served by (checked against ``pg_indexes`` and EXPLAIN).
    indexes: tuple[str, ...] = ()
    #: Columns with a day (date filter) and a department (department filter); None: the filter excludes it.
    day: str | None = None
    department: str | None = None


DOC_EXPR = "folded"
FORM_EXPR = (
    "onvizit_fold(service_code || ' ' || service_name || ' ' || coalesce(service_id, '') || ' '"
    " || department || ' ' || coalesce(form_code, ''))"
)
PROMPT_EXPR = "onvizit_fold(prompt_id || ' ' || note || ' ' || status)"
LINE_REPORT_EXPR = (
    "onvizit_fold(category || ' ' || coalesce(item_id, '') || ' ' || coalesce(wording_id, '') || ' '"
    " || coalesce(clip_id, '') || ' ' || coalesce(department, ''))"
)
MEDIA_JOB_EXPR = (
    "onvizit_fold(kind || ' ' || provider || ' ' || status || ' ' || coalesce(failure_reason, ''))"
)
AUDIT_EXPR = "onvizit_fold(action || ' ' || target_type || ' ' || target_id)"
ACCOUNT_EXPR = "onvizit_fold(username || ' ' || (roles::text))"

#: Who reads the audit log: the operator and the auditor (the same roles as the account list).
AUDIT_READERS = admin_accounts.READERS
#: The question catalogue's media jobs are listed to every signed-in admin (``GET /catalogue/media/jobs``);
#: the search shows them to the roles that can act on them.
MEDIA_JOB_READERS = tuple(dict.fromkeys((*media.MEDIA_ROLES, "clinical_approver")))

SOURCES: tuple[Source, ...] = (
    Source("page", CLIENT, (), None, ("label_tr", "label_en")),
    Source("action", CLIENT, (), None, ("label_tr", "label_en")),
    Source("setting", CLIENT, (), "ayarlar", ("key", "label_tr", "label_en", "help_tr", "help_en")),
    Source("connection", CLIENT, (), "baglantilar", ("target", "label_tr")),
    Source(
        "question",
        SERVER,
        (),
        "sorular",
        ("item_id", "label", "text", "wording_id", "department"),
        table="search_doc",
        expr=DOC_EXPR,
        indexes=("search_doc_fts", "search_doc_trgm", "search_doc_source"),
        department="department",
    ),
    Source(
        "icd",
        SERVER,
        (),
        "icd",
        ("code", "title_tr", "title_en"),
        table="search_doc",
        expr=DOC_EXPR,
        indexes=("search_doc_fts", "search_doc_trgm", "search_doc_source"),
    ),
    Source(
        "form",
        SERVER,
        (),
        "formlar",
        ("service_code", "service_name", "service_id", "department", "form_code"),
        table="department_form_routes",
        expr=FORM_EXPR,
        indexes=("search_form_fts", "search_form_trgm"),
        department="department",
    ),
    Source(
        "prompt",
        SERVER,
        (),
        "istemler",
        ("prompt_id", "note", "status"),
        table="prompt_version",
        expr=PROMPT_EXPR,
        indexes=("search_prompt_fts", "search_prompt_trgm"),
    ),
    Source(
        "record",
        SERVER,
        admin_previsit.VIEWERS,
        "kayitlar",
        ("id", "session_id", "appointment_id", "visit_date"),
        patient_data=True,
        filters=("department_code", "red", "completion"),
        table="previsit_record",
        indexes=(
            "previsit_record_pkey",
            "search_record_session",
            "search_record_appointment",
            "previsit_by_day",
        ),
        day="visit_date",
        department="department_code",
    ),
    Source(
        "trace",
        SERVER,
        OPERATOR,
        "izler",
        ("id", "started_on"),
        patient_data=True,
        filters=("department", "red"),
        table="conversation_trace",
        indexes=("conversation_trace_pkey", "conversation_trace_started_on"),
        day="started_on",
        department="department",
    ),
    Source(
        "line_report",
        SERVER,
        OPERATOR,
        "bildirimler",
        ("id", "trace_id", "category", "item_id", "wording_id", "clip_id", "department", "reported_on"),
        table="line_report",
        expr=LINE_REPORT_EXPR,
        indexes=(
            "line_report_pkey",
            "search_line_report_fts",
            "search_line_report_trgm",
            "search_line_report_trace",
            "line_report_reported_on",
        ),
        day="reported_on",
        department="department",
    ),
    Source(
        "media_job",
        SERVER,
        MEDIA_JOB_READERS,
        "sorular",
        ("id", "kind", "provider", "status", "failure_reason"),
        table="media_job",
        expr=MEDIA_JOB_EXPR,
        indexes=(
            "media_job_pkey",
            "search_media_job_fts",
            "search_media_job_trgm",
            "search_media_job_created",
        ),
        day="created_at",
    ),
    Source(
        "audit",
        SERVER,
        AUDIT_READERS,
        None,
        ("action", "target_type", "target_id", "at"),
        table="audit_log",
        expr=AUDIT_EXPR,
        indexes=("search_audit_fts", "search_audit_trgm", "search_audit_at"),
        day="at",
    ),
    Source(
        "account",
        SERVER,
        admin_accounts.READERS,
        "hesaplar",
        ("username", "roles"),
        table="admin_users",
        expr=ACCOUNT_EXPR,
        indexes=("search_account_fts", "search_account_trgm"),
    ),
)
BY_ID = {s.id: s for s in SOURCES}
SERVER_SOURCES = tuple(s for s in SOURCES if s.where == SERVER)
#: Indexes made only when ``pg_trgm`` could be created.
TRIGRAM_INDEXES = frozenset(name for s in SOURCES for name in s.indexes if name.endswith("_trgm"))

#: Role names as the panel shows them (``role.*`` in the panel's texts), so "denetçi" finds the auditors.
ROLE_LABELS = {
    "platform_operator": ("Platform operatörü", "Platform operator"),
    "content_author": ("İçerik yazarı", "Content author"),
    "content_reviewer": ("İçerik denetçisi", "Content reviewer"),
    "auditor": ("Denetçi", "Auditor"),
    "records_viewer": ("Kayıt görüntüleyici", "Records viewer"),
    "clinical_approver": ("Klinik onaylayıcı", "Clinical approver"),
}


#: Who may open each admin page (the panel's ``PANEL_PAGES`` roles; empty: every signed-in admin). A result
#: links to a page only for a role that may open it.
PAGE_ROLES: dict[str, tuple[str, ...]] = {
    "genel-bakis": (),
    "izleme": (),
    "hizmet-hedefleri": (),
    "degerlendirmeler": (),
    "test-ve-kabul": ("platform_operator", "auditor"),
    "bolum-eslemesi": (),
    "ayarlar": (),
    "hesaplar": admin_accounts.READERS,
    "kayitlar": admin_previsit.VIEWERS,
    "arastirma": OPERATOR,
    "izler": OPERATOR,
    "katilim": OPERATOR,
    "bildirimler": OPERATOR,
    "test-hastalari": OPERATOR,
    "sorular": (),
    "icd": (),
    "formlar": (),
    "baglantilar": (),
    "adresler": (),
    "istemler": (),
    "hesabim": (),
    # Pages the release train added (#325 error origin, #324 SQL explorer, #408 kiosk errors, backups).
    "hata-kaynagi": OPERATOR,
    "veritabani": ("platform_operator", "auditor"),
    "kiosk-hatalari": (),
    "yedekler": (),
}


def may_open(page: str | None, roles: frozenset[str] | set[str]) -> bool:
    if page is None or page not in PAGE_ROLES:
        return False
    wanted = PAGE_ROLES[page]
    return not wanted or bool(roles & set(wanted))


def visible(source: Source, roles: frozenset[str] | set[str]) -> bool:
    return not source.roles or bool(roles & set(source.roles))


def allowed(roles: frozenset[str] | set[str]) -> list[Source]:
    """The server sources these roles may see: a result a role cannot open is never shown to it."""
    return [s for s in SERVER_SOURCES if visible(s, roles)]
