# What the appointment (randevu) service should return

For the hospital IT team. The booth sends `POST {appointments.url}` with `{"tc": "<11 digits>", "date": "YYYY-MM-DD"}`. It needs one JSON answer per person and date, listing every appointment that day. Field names can be your own: the admin panel's `appointments.field_map` maps them. What matters is that these values are present.

## Required
| Value | Example | Why |
| --- | --- | --- |
| Appointment id (unique, stable) | `RV-0000000001` | One pre-visit row per appointment; links the doctor's record |
| Appointment date and time | `2026-12-19`, `10:30` (or one ISO date-time) | Picks the right appointment; shown to staff |
| **Department code** (the hospital's own stable code, never a free-text name) | `1203` or `KARD` | Chooses the question set, the form and the doctor's view |
| **Department name** (as the hospital writes it) | `Kardiyoloji Polikliniği` | Shown on the check screen; a fallback for matching |
| Patient age **or** birth date | `47` / `1979-03-02` | Age-dependent questions (children, pregnancy, burns); never asked again |
| Patient sex | `K`/`E` or `F`/`M` | Sex-dependent questions; never asked again |

## Strongly recommended
| Value | Example | Why |
| --- | --- | --- |
| **Sub-unit / clinic code and name** (poliklinik, branch) | `1203-02`, `Ritim Polikliniği` | Finer matching when one department has several clinics |
| **Examination-form code** used for this appointment | the form id in your "Bölüm formları" export | Picks exactly the right form map; no guessing from names |
| Visit type | `ilk` / `kontrol` | A follow-up visit can use the previous-visit context |
| Doctor id and name | `D-0001`, `Dr. …` | Shown on the check screen and the card |
| Patient id / protocol no | `P-000001`, `PR-000001` | Kept with the row for your systems |
| Appointment status | `aktif` / `iptal` / `geldi` | A cancelled appointment is never offered |
| Patient's language, if recorded | `tr`, `ar`, `en`, `ru` | Opens the booth in that language |

## Department codes: please also send the full list once
Send a **list of every department and clinic code with its name** (no patient data), as CSV or JSON. We map each code once to one of our question sets, in the admin panel or with `onvizitctl department-route set`. Codes we don't know fall back to the general set, and the panel lists them so they can be mapped.

Our question sets: `beyin_cerrahisi, dahiliye, dermatoloji, dis_hekimligi, endokrinoloji, enfeksiyon_hastaliklari, fiziksel_tip_rehabilitasyon, gastroenteroloji, genel, genel_cerrahi, gogus_hastaliklari, goz_hastaliklari, hematoloji, kadin_dogum, kalp_damar_cerrahisi, kardiyoloji, kulak_burun_bogaz, nefroloji, noroloji, ortopedi, pediatri, plastik_cerrahi, psikiyatri, romatoloji, tibbi_onkoloji, uroloji`.

## Answers we handle
| Answer | Meaning |
| --- | --- |
| `200` with one or more appointments | Found |
| `404`, or `200` with an empty list | No appointment that day |
| `401`/`403` | Wrong key: the panel shows a configuration fault |
| `5xx`/timeout | The booth says the service is unavailable and offers to call staff |

## Rules
- HTTPS inside the hospital network; a bearer key if you use one (set in the panel, never shown again).
- The TC number goes only in the request body, never in a URL, and is never logged on our side.
- Return only that person's appointments for the requested date.
