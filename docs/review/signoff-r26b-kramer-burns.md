# Sign-off revision 26b (signed, decision 124): Kramer's rule and the burned body surface area (two body-map modes)

Owner approval of 2026-12-21 to build both modes; this is the short list to sign in one line. **Signed by the clinical owner (clinician role) on 2026-12-21, decision 124.** File: `content/overlays/body_map_modes_tr.yaml`; runtime setting `localisation.modes` (off). Both are
record only: no triage rule reads them, red stays only what the signed rules say, and the patient never sees
"Kramer", a zone, a bilirubin range or a percentage. Everything is text and region codes: it works the same
with the on-prem text-only model (no image input anywhere; the body map sends codes, never a picture).

**BLUF — sign or change:** the 2 spoken questions and 1 read-back (tr/en/ar/ru), the 2 record sentences, the
Kramer zone table (5 rows), the Lund–Browder table (5 age bands × 19 parts), the rule-of-nines groups
(8), the region shares (84 rows), the triggers and the age rule. Viva's clips: **146 ElevenLabs characters**
(the two Turkish questions; the read-back names the region, so Vela says it live).

## 1. Patient lines

| id | Türkçe | chars | English | العربية | Русский |
|---|---|---|---|---|---|
| K-question | Sarılık bebeğin vücudunda nereye kadar iniyor? Sarılığın görüldüğü en alt yere dokunun. | 87 | How far down the baby's body does the yellow colour go? Touch the lowest place where you see it. | إلى أي حد ينزل اللون الأصفر في جسم الطفل؟ المس أدنى مكان تراه فيه. | Насколько низко по телу ребёнка заходит желтизна? Коснитесь самого нижнего места, где она видна. |
| B-question | Yanık vücudunuzun nerelerinde? Yanan bütün yerlere dokunun. | 59 | Where on your body is the burn? Touch every place that is burned. | أين الحرق في جسمك؟ المس كل مكان محروق. | Где на вашем теле ожог? Коснитесь всех обожжённых мест. |
| K-read-back (has {region}) | Sarılık şuraya kadar: {region}. | 31 | The yellow colour goes down to: {region}. | يصل اللون الأصفر إلى: {region}. | Желтизна доходит до: {region}. |

## 2. Record sentences (Turkish, for the doctor)

| key | Türkçe |
|---|---|
| Kramer | Kramer zon {zone}: {zone_name} (yaklaşık serum bilirubini {range} mg/dL; görsel tahmin, ölçüm değildir). |
| Yanık | Yanık yüzey alanı: yaklaşık %{percent} TVYA ({method}; hastanın gösterdiği yerlerden tahmin, muayene ile doğrulanmalıdır). |
| method: Lund–Browder | Lund–Browder, {band} yaş grubu |
| method: rule of nines | dokuzlar kuralı |

Example: "Kramer zon 2: göbeğin üstüne kadar gövde (yaklaşık serum bilirubini 5–12 mg/dL; görsel tahmin, ölçüm değildir)."
Example: "Yanık yüzey alanı: yaklaşık %2,5 TVYA (dokuzlar kuralı; hastanın gösterdiği yerlerden tahmin, muayene ile doğrulanmalıdır)."

## 3. When each mode is asked

- Kramer: a children's department (pediatri) and a story word: sarilik, sarardi, sarari, sapsari, sari ol. The parent taps the lowest place the yellow reaches; the zone is the highest zone tapped (every zone above it fills with it).
- Burns: any department and a story word: yandi, yanik, yaktim, hasland, kaynar su, sicak su dok. The patient (or a relative) taps every burned place.
- Age rule: Lund–Browder bands under 18 years (from the appointment age); 18 and over, and an unknown age, the rule of nines.
- Asked once per session, after the red flags, like the place question; "not sure" records nothing.

## 4. Kramer zones (approximate serum bilirubin, Kramer 1969)

| zone | Türkçe (record) | bilirubin mg/dL (approx.) | regions tapped (patient words) |
|---|---|---|---|
| 1 | Baş ve boyun | 4–8 | Başın tepesi, Alın, Başın arkası, Burun, Ağız ve dişler, Boynun önü, Boynun arkası (ense), Başın sağ yanı, Başın sol yanı, Sağ şakak, Sol şakak, Sağ göz ve çevresi, Sol göz ve çevresi, Sağ kulak, Sol kulak, Sağ yanak, Sol yanak, Çenenin sağı, Çenenin solu, Boynun sağ yanı, Boynun sol yanı |
| 2 | Göbeğin üstüne kadar gövde | 5–12 | Göğsün ortası, Sırtın ortası, Mide çukuru (göbeğin üstü), Göğsün sağı, Göğsün solu, Sırtın sağı (kürek kemiği), Sırtın solu (kürek kemiği), Sağ üst karın (kaburgaların altı), Sol üst karın (kaburgaların altı), Sağ omuz, Sol omuz, Sağ üst kol, Sol üst kol |
| 3 | Göbeğin altı ve uyluklar | 8–16 | Göbeğin çevresi, Göbeğin altı, kasığın ortası, Belin ortası, Cinsel bölge, Karnın sağ yanı, Karnın sol yanı, Sağ alt karın, Sol alt karın, Sağ kasık, Sol kasık, Belin sağı, Belin solu, Sağ yan (böğür), Sol yan (böğür), Sağ kalça, Sol kalça, Sağ uyluk, Sol uyluk |
| 4 | Kollar ve bacakların alt kısmı | 11–18 | Sağ dirsek, Sol dirsek, Sağ ön kol, Sol ön kol, Sağ el bileği, Sol el bileği, Sağ diz, Sol diz, Sağ baldır ve kaval kemiği, Sol baldır ve kaval kemiği, Sağ ayak bileği, Sol ayak bileği |
| 5 | Avuç içleri ve ayak tabanları | 15 ve üzeri | Sağ el, Sol el, Sağ avuç içi, Sol avuç içi, Sağ elin üstü, Sol elin üstü, Sağ başparmak, Sol başparmak, Sağ elin parmakları, Sol elin parmakları, Sağ ayak, Sol ayak, Sağ ayağın üstü, Sol ayağın üstü, Sağ ayak tabanı, Sol ayak tabanı, Sağ topuk, Sol topuk, Sağ ayak parmakları, Sol ayak parmakları |

## 5. Lund–Browder (% of the body, both surfaces) by age band

| part | 0–0 y | 1–4 y | 5–9 y | 10–14 y | 15–17 y |
|---|---|---|---|---|---|
| head | 19.0 | 17.0 | 13.0 | 11.0 | 9.0 |
| neck | 2 | 2 | 2 | 2 | 2 |
| anterior_trunk | 13 | 13 | 13 | 13 | 13 |
| posterior_trunk | 13 | 13 | 13 | 13 | 13 |
| genitalia | 1 | 1 | 1 | 1 | 1 |
| buttock_sag | 2.5 | 2.5 | 2.5 | 2.5 | 2.5 |
| upper_arm_sag | 4 | 4 | 4 | 4 | 4 |
| lower_arm_sag | 3 | 3 | 3 | 3 | 3 |
| hand_sag | 2.5 | 2.5 | 2.5 | 2.5 | 2.5 |
| thigh_sag | 5.5 | 6.5 | 8.0 | 8.5 | 9.0 |
| lower_leg_sag | 5.0 | 5.0 | 5.5 | 6.0 | 6.5 |
| foot_sag | 3.5 | 3.5 | 3.5 | 3.5 | 3.5 |
| buttock_sol | 2.5 | 2.5 | 2.5 | 2.5 | 2.5 |
| upper_arm_sol | 4 | 4 | 4 | 4 | 4 |
| lower_arm_sol | 3 | 3 | 3 | 3 | 3 |
| hand_sol | 2.5 | 2.5 | 2.5 | 2.5 | 2.5 |
| thigh_sol | 5.5 | 6.5 | 8.0 | 8.5 | 9.0 |
| lower_leg_sol | 5.0 | 5.0 | 5.5 | 6.0 | 6.5 |
| foot_sol | 3.5 | 3.5 | 3.5 | 3.5 | 3.5 |

## 6. Rule of nines (adults)

| group | % | parts (weighted inside the group by the adult Lund–Browder weights) |
|---|---|---|
| Baş ve boyun | 9 | head, neck |
| Sağ kol | 9 | upper_arm_sag, lower_arm_sag, hand_sag |
| Sol kol | 9 | upper_arm_sol, lower_arm_sol, hand_sol |
| Gövde önü | 18 | anterior_trunk |
| Gövde arkası | 18 | posterior_trunk, buttock_sag, buttock_sol |
| Sağ bacak | 18 | thigh_sag, lower_leg_sag, foot_sag |
| Sol bacak | 18 | thigh_sol, lower_leg_sol, foot_sol |
| Perine | 1 | genitalia |

## 7. Region shares (each part's regions add up to 1; a coarse region alone is the whole part)

| part | region (patient words) | share |
|---|---|---|
| head | Alın | 0.0455 |
| head | Burun | 0.0455 |
| head | Ağız ve dişler | 0.0455 |
| head | Sağ şakak | 0.0455 |
| head | Sol şakak | 0.0455 |
| head | Sağ göz ve çevresi | 0.0455 |
| head | Sol göz ve çevresi | 0.0455 |
| head | Sağ yanak | 0.0455 |
| head | Sol yanak | 0.0455 |
| head | Çenenin sağı | 0.0455 |
| head | Çenenin solu | 0.0455 |
| head | Başın arkası | 0.3 |
| head | Başın tepesi | 0.04 |
| head | Başın sağ yanı | 0.04 |
| head | Başın sol yanı | 0.04 |
| head | Sağ kulak | 0.04 |
| head | Sol kulak | 0.04 |
| neck | Boynun önü | 0.25 |
| neck | Boynun arkası (ense) | 0.5 |
| neck | Boynun sağ yanı | 0.125 |
| neck | Boynun sol yanı | 0.125 |
| anterior_trunk | Göğsün ortası | 0.1538 |
| anterior_trunk | Göğsün sağı | 0.1538 |
| anterior_trunk | Göğsün solu | 0.1538 |
| anterior_trunk | Mide çukuru (göbeğin üstü) | 0.0513 |
| anterior_trunk | Göbeğin çevresi | 0.0513 |
| anterior_trunk | Göbeğin altı, kasığın ortası | 0.0513 |
| anterior_trunk | Sağ üst karın (kaburgaların altı) | 0.0513 |
| anterior_trunk | Sol üst karın (kaburgaların altı) | 0.0513 |
| anterior_trunk | Karnın sağ yanı | 0.0513 |
| anterior_trunk | Karnın sol yanı | 0.0513 |
| anterior_trunk | Sağ alt karın | 0.0513 |
| anterior_trunk | Sol alt karın | 0.0513 |
| anterior_trunk | Sağ kasık | 0.0385 |
| anterior_trunk | Sol kasık | 0.0385 |
| posterior_trunk | Sırtın ortası | 0.1538 |
| posterior_trunk | Sırtın sağı (kürek kemiği) | 0.1538 |
| posterior_trunk | Sırtın solu (kürek kemiği) | 0.1538 |
| posterior_trunk | Belin ortası | 0.1154 |
| posterior_trunk | Belin sağı | 0.1154 |
| posterior_trunk | Belin solu | 0.1154 |
| posterior_trunk | Sağ yan (böğür) | 0.0962 |
| posterior_trunk | Sol yan (böğür) | 0.0962 |
| genitalia | Cinsel bölge | 1.0 |
| buttock_sag | Sağ kalça | 1.0 |
| upper_arm_sag | Sağ omuz | 0.25 |
| upper_arm_sag | Sağ üst kol | 0.5 |
| upper_arm_sag | Sağ dirsek | 0.25 |
| lower_arm_sag | Sağ ön kol | 0.6667 |
| lower_arm_sag | Sağ el bileği | 0.3333 |
| hand_sag | Sağ el | 1.0 |
| hand_sag | Sağ avuç içi | 0.3 |
| hand_sag | Sağ elin üstü | 0.3 |
| hand_sag | Sağ başparmak | 0.1 |
| hand_sag | Sağ elin parmakları | 0.3 |
| thigh_sag | Sağ uyluk | 1.0 |
| lower_leg_sag | Sağ diz | 0.2 |
| lower_leg_sag | Sağ baldır ve kaval kemiği | 0.7 |
| lower_leg_sag | Sağ ayak bileği | 0.1 |
| foot_sag | Sağ ayak | 1.0 |
| foot_sag | Sağ ayağın üstü | 0.36 |
| foot_sag | Sağ ayak tabanı | 0.36 |
| foot_sag | Sağ topuk | 0.14 |
| foot_sag | Sağ ayak parmakları | 0.14 |
| buttock_sol | Sol kalça | 1.0 |
| upper_arm_sol | Sol omuz | 0.25 |
| upper_arm_sol | Sol üst kol | 0.5 |
| upper_arm_sol | Sol dirsek | 0.25 |
| lower_arm_sol | Sol ön kol | 0.6667 |
| lower_arm_sol | Sol el bileği | 0.3333 |
| hand_sol | Sol el | 1.0 |
| hand_sol | Sol avuç içi | 0.3 |
| hand_sol | Sol elin üstü | 0.3 |
| hand_sol | Sol başparmak | 0.1 |
| hand_sol | Sol elin parmakları | 0.3 |
| thigh_sol | Sol uyluk | 1.0 |
| lower_leg_sol | Sol diz | 0.2 |
| lower_leg_sol | Sol baldır ve kaval kemiği | 0.7 |
| lower_leg_sol | Sol ayak bileği | 0.1 |
| foot_sol | Sol ayak | 1.0 |
| foot_sol | Sol ayağın üstü | 0.36 |
| foot_sol | Sol ayak tabanı | 0.36 |
| foot_sol | Sol topuk | 0.14 |
| foot_sol | Sol ayak parmakları | 0.14 |

## Counts

- Patient lines: 3 (× 4 languages); record sentences: 4; table rows: 192; Viva characters: 146.

Signed by: — (not signed)
