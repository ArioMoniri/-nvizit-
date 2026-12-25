"""The masked views of the SQL explorer: one view in the ``explorer`` schema per table, and what each column
becomes in it.

Every column of every table is named here once, with what the view shows of it:

- ``show``: the value as stored (codes, ids, counts, times, hashes, signed wording);
- ``ref``: a keyed 16-hex pseudonym (``explorer.ref``; the key is in ``explorer_key``, which no reader can
  see): the same TC number or appointment gives the same pseudonym, so rows can be counted and joined, but
  the value is not in the view and cannot be looked up from it;
- ``initial``: the first letter of a name;
- ``chars`` / ``bytes``: the length of a patient's text, a JSON document or a file, never its content;
- ``redact``: text with every run of ten or more digits (a TC number, a phone) replaced by ``#``;
- ``omit``: not in the view at all (password and code secrets, token hashes, sealed values, signatures).

The views are made again after every migration run (``migrations/env.py``: dropped before, rebuilt after),
so a migration may change a table freely and the views follow the code. A column a migration adds is not
in any view until it is named here; ``tests/test_sql_explorer.py`` fails until it is. A table that is not
here and not in :data:`EXCLUDED` has no view. A column named here that the table does not have (an older
revision, during a downgrade) is left out.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

SCHEMA = "explorer"
READONLY_ROLE = "onvizit_readonly"
TREATMENTS = ("show", "ref", "initial", "chars", "bytes", "redact", "omit")

#: Tables with no view, and why.
EXCLUDED: dict[str, str] = {
    "explorer_key": "the pseudonym key of the explorer itself",
    "explorer_saved_query": "each admin's own saved queries; the explorer lists them by account",
}


def _parse(spec: str) -> dict[str, dict[str, str]]:
    """``table: col col=how ...`` lines; an indented line goes on with the table above it."""
    views: dict[str, dict[str, str]] = {}
    current: dict[str, str] = {}
    for line in spec.strip().splitlines():
        if not line.startswith(" "):
            table, _, line = line.partition(":")
            current = views.setdefault(table.strip(), {})
        for item in line.split():
            name, _, how = item.partition("=")
            current[name] = how or "show"
    return views


#: table -> column -> treatment. ``col`` alone is ``col=show``.
VIEWS: dict[str, dict[str, str]] = _parse(
    """
acceptance_patient: id label tc=ref first_name=initial last_name=initial sex age_years
    department_code department_name doctor_name appointment_time created_at updated_at updated_by
acceptance_run: id kind kit phase passed rows started_at finished_at
admin_sessions: token_hash=omit user_id scope totp_version=omit created_at last_seen_at destroyed_at
admin_users: id username roles password_hash=omit must_change_password password_expires_at
    totp_secret=omit totp_pending=omit totp_version=omit totp_last_step=omit failed_count
    locked_until disabled_at last_login_at created_at
alembic_version: version_num
audit_checkpoint_timestamps: id checkpoint_id tsa_host token=omit gen_time serial created_at
audit_checkpoints: id day heads digest created_at
audit_log: id stream actor_sub actor_realm action target_type target_id details=redact at prev_hash
    hash
booth_cookies: token_hash=omit session_id created_at last_seen_at destroyed_at
booth_devices: id label token_hash=omit enrolled_at enrolled_by last_seen_at revoked_at is_test
clip_kit: id direction file_sha256 request_id lines accepted details actor_sub actor_role created_at
consent_ledger: id session_id scope action terms_version text_sha256 actor withdrawal_code_hash=omit
    at
context_question: id session_id previsit_id seq question_id parent_id kind step wording answer_type
    span_start span_end spans=chars span_sha256 context_sha256 question_text=chars text_sha256 state
    status answer_text=chars why_count run_id validator frames_version planned_at asked_at
    answered_at
conversation_trace: id group_hash opened_at cursor started_on department language red closed
    end_reason questions replies unread reasks premise_denials side_questions model_calls
    model_errors
conversation_trace_event: trace_id seq kind t_ms item_id wording_id speaker data=chars
department_discovered: match_key code name first_seen last_seen count suggested suggestion state
department_form_activations: seq service_code version reason activated_at activated_by
department_form_imports: seq created_at created_by source_sha256 general_selectors summary
department_form_routes: service_code service_name department updated_at updated_by service_id
    form_code
department_form_versions: seq import_seq service_code version form_sha256 field_map selectors
    summary created_at created_by
department_route_aliases: match_key label department updated_at updated_by source
department_route_misses: match_key seen_on code name count
department_service_imports: seq created_at created_by source_sha256 summary
endpoint_hourly: endpoint hour boot ok bad client_error disabled
endpoint_incident: id endpoint started_at ended_at code
endpoint_state: endpoint last_success_at last_error_at last_error_code down_since down_code first_seen_at
    updated_at
endpoint_call: id at service endpoint method route query status ok ms bytes retries caller error_code
    error_shape request_shape
eval_run: id lane passed metrics telemetry ran_at
events: id session_id seq type payload=chars at prev_hash hash
gpu_command: id kind action_id requested_by created_at applied_at outcome
gpu_policy: id schedule idle_minutes daily_cost_cap_cents action_id updated_by updated_at
gpu_usage: report_id day runtime_s cost_cents instance_type reported_at
icd_table_activations: seq version reason activated_at activated_by
icd_table_files: version_seq name sha256 content=bytes
icd_table_versions: seq created_at created_by base changed manifest_sha256 summary
intake_recordings: id session_id object_key=omit content_type sha256 bytes created_at language
kiosk_error: id reference day at kiosk kiosk_label error_class endpoint method code status correlation_id
    source
line_report: id trace_id reported_on category department item_id wording_id clip_id live speaker
    language note=chars handled_at handled_by
    reported_at screen app_version kit_version line_key
lookup_ticket: id kiosk_id tc=ref result=chars created_at expires_at
media_asset: kind clip_sha256 language provider fingerprint bytes duration_ms job_id rendered_at
    quality master audio_sha256
media_job: id kind provider paid status failure_reason items item_count done_count failed_count
    characters requested_by requested_role created_at started_at finished_at quality upgrade
media_quote: id token_sha256=omit kind provider paid items item_count characters requested_by
    created_at expires_at used_at quality upgrade
medlog: id run_id session_id stage lane model_id model_version input_ref output_ref=chars
    schema_valid latency_ms created_at prev_hash hash
medlog_pending_judgements: run_id lane stage output_ref=chars session_id created_at
metric_rollup: bucket metric series n total hist
model_line: lane provider endpoint_host model timeout_ms enabled reported_at
model_registry: lane provider endpoint model timeout_ms enabled updated_at updated_by
pack_promotions: id department pack_hash action_id promoted_at canary_percent
pending_actions: id kind target payload=chars requested_by approved_by status created_at expires_at
    decided_at
pii_vault: id session_id kind ciphertext=omit nonce=omit wrapped_key=omit key_id created_at
previsit_record: id tc=ref appointment_id=ref identifiers=chars visit_date appointment_time
    department department_code doctor previous_context=chars previous_context_at status revision
    session_id content_json=chars html=chars patient_story=chars patient_story_approved_at red
    red_at research_refs=chars created_at updated_at written_on written_at is_test completion
    stopped_at=chars
    patient_number=ref branch_code doctor_code clinical_severity link_cancelled_at
previsit_revision: previsit_id revision session_id change_kind changed_parts content_json=chars
    html=chars patient_story=chars red content_sha256 written_on written_at completion
prompt_version: id prompt_id version body body_sha256 note status created_at created_by activated_at
    activated_by
purged_event: id session_id seq hash at
purged_revision: previsit_id revision content_sha256 written_at
question_overlay_draft: id department language item_key signed_text_sha256 text text_sha256
    author_sub author_role created_at updated_at
question_overlay_signoff: id department language item_key action signed_text_sha256 text text_sha256
    clip_sha256 author_sub author_role approver_sub approver_role decided_at
readalong_events: seq research_id recorded_on language consent_terms_version consent_text_sha256 screen
    wording_id text_sha256 alignment_source text_chars sentences duration_ms started_ms ended_ms played_ms
    completed pauses pause_ms replays from_here scrolled_ahead rate events=chars
readback_texts: session_id summary_hash text_ref run_id
recordings: id session_id object_key=omit sha256 document_hash duration_ms transcript_match
    created_at
research_reading: research_id read_on department language sentences_total words_total sentences_read
    words_read duration_ms completion stopped_at_word
research_records: research_id withdrawal_code_sha256=omit object_keys=omit created_at language
    code_hash_scheme is_test
research_word_timing: research_id n source duration_ms words_total words_read words=chars
runtime_secret: name sealed=omit fingerprint version updated_at updated_by
runtime_settings: key value version updated_at updated_by
runtime_settings_history: version key old_value new_value forced changed_at changed_by
search_doc: id source ref code title detail department href body=chars folded=chars
search_source_state: source fingerprint rows refreshed_at
session_projection: session_id status screen department booked_department mode triage_level red
    answered estimated_total progress_fraction finish_early furthest_screen identity_ref=omit
    started_at last_event_at completed_at signed_at closed_at resume_until last_seq language
    clinical_severity
signed_documents: id session_id document_hash payload_sha256 document_ref signature=omit key_id
    signature_image_key=omit signed_at
stats_reset: id stats_group reset_at requested_by approved_by action_id
step_spans: seq trace_id span_id parent_id service step started_at duration_ms status error_class
    error_code check_id check_at origin_step origin fingerprint links=chars attrs=chars
structure_draft: id department base_pack_hash changes revision_sha256 author_sub author_role
    created_at updated_at
structure_signoff: id department action base_pack_hash changes approved_sha256 pack_hash
    replaced_sha256 author_sub author_role signer_sub signer_role decided_at
usage_event: id line outcome latency_ms characters at purpose queue_ms tokens_in tokens_out
"""
)

#: What the explorer says about a masked column (the column's comment, shown in the schema tree).
NOTES = {
    "ref": "Anahtarlı özet (16 hane): aynı değer aynı özeti verir; değerin kendisi görünmez.",
    "initial": "Yalnızca baş harf.",
    "chars": "İçerik değil, uzunluğu (karakter).",
    "bytes": "İçerik değil, boyutu (bayt).",
    "redact": "On ve daha çok haneli sayılar (TC, telefon) # ile değiştirildi.",
}
SUFFIX = {
    "show": "",
    "ref": "_ref",
    "initial": "_initial",
    "chars": "_chars",
    "bytes": "_bytes",
    "redact": "",
}
LONG_DIGITS = r"[0-9]([ .-]?[0-9]){9,}"


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def expression(column: str, how: str) -> str:
    """The view's expression for a column of the source table ``t``."""
    c = f"t.{_ident(column)}"
    return {
        "show": c,
        "ref": f"{SCHEMA}.ref({c}::text)",
        "initial": f"upper(left(btrim({c}::text), 1))",
        "chars": f"char_length({c}::text)",
        "bytes": f"octet_length({c})",
        "redact": f"regexp_replace({c}::text, '{LONG_DIGITS}', '#', 'g')",
    }[how]


def output_name(column: str, how: str) -> str:
    return column + SUFFIX[how]


def view_sql(table: str, present: set[str]) -> tuple[str, list[tuple[str, str]]]:
    """``CREATE VIEW`` for ``table`` over the columns it has, and the (column, comment) pairs to set."""
    select: list[str] = []
    notes: list[tuple[str, str]] = []
    for column, how in VIEWS[table].items():
        if how == "omit" or column not in present:
            continue
        name = output_name(column, how)
        select.append(f"{expression(column, how)} AS {_ident(name)}")
        if how in NOTES:
            notes.append((name, NOTES[how]))
    body = ",\n    ".join(select)
    sql = (
        f"CREATE VIEW {SCHEMA}.{_ident(table)} WITH (security_barrier) AS\n"
        f"SELECT\n    {body}\nFROM public.{_ident(table)} AS t"
    )
    return sql, notes


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def drop(connection: Connection) -> None:
    """Drops every view of the explorer schema, so a migration may change the tables under them."""
    names = connection.execute(
        text("SELECT viewname FROM pg_views WHERE schemaname = :s ORDER BY viewname"), {"s": SCHEMA}
    ).scalars()
    for name in list(names):
        connection.exec_driver_sql(f"DROP VIEW IF EXISTS {SCHEMA}.{_ident(name)} CASCADE")


def rebuild(connection: Connection) -> list[str]:
    """Makes the views again for the tables this revision has. Nothing when the schema is not there yet
    (a revision before 0030). Returns the names of the views made."""
    if connection.execute(text("SELECT to_regnamespace(:s)"), {"s": SCHEMA}).scalar() is None:
        return []
    drop(connection)
    rows = connection.execute(
        text(
            "SELECT c.relname, a.attname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid"
            " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r'"
            " AND a.attnum > 0 AND NOT a.attisdropped"
        )
    ).all()
    present: dict[str, set[str]] = {}
    for table, column in rows:
        present.setdefault(table, set()).add(column)
    made: list[str] = []
    for table in sorted(VIEWS):
        if table not in present:
            continue
        sql, notes = view_sql(table, present[table])
        connection.exec_driver_sql(sql)
        connection.exec_driver_sql(
            f"COMMENT ON VIEW {SCHEMA}.{_ident(table)} IS {_literal('Maskeli görünüm: public.' + table)}"
        )
        for name, note in notes:
            connection.exec_driver_sql(
                f"COMMENT ON COLUMN {SCHEMA}.{_ident(table)}.{_ident(name)} IS {_literal(note)}"
            )
        made.append(table)
    role = text("SELECT 1 FROM pg_roles WHERE rolname = :r")
    if connection.execute(role, {"r": READONLY_ROLE}).scalar():
        connection.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA {SCHEMA} TO {READONLY_ROLE}")
    return made
