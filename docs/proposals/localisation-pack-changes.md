# Proposal: pack changes for body-site localisation (follow-up to `claude/localise-complaint`)

Status: **draft, not signed.** Apply only after pack revision 11 has landed (it rewrites `content/packs/**`
and `content/decision/**`), then send it to the clinical owner for re-signing. Nothing here is live.

Source: the doctor panel "Önvizit: body-site localisation" (2026-12-12; FP, EM/IM, GS, urology,
orthopaedics, neurology, gynaecology) and sim round 10 review (C2, M1, M5, m1, m7). The code branch
`claude/localise-complaint` builds what needs no pack change: the body-site table
`content/lexicon/body_sites_tr.yaml` (draft), the `diger` stopgap with a neutral label, the two-way
`pain_sites` ↔ `pain_location` bridge, the restatement rules, and the gated "Nerede?" question
(`ONVIZIT_SITE_ASK`, off). Each change below says which stopgap it replaces.

## 1. Pain-site options and aliases (panel M1, M2)

| # | Pack | Change | Replaces stopgap |
|---|---|---|---|
| P1 | `common.yaml` `pain_sites` | Add options `omuz` "Omuz", `el` "El veya el bileği", `diz` "Diz", `kalca` "Kalça", `kasik` "Kasık", `makat` "Makat bölgesi", `cinsel_bolge` "Cinsel bölge", `yuz` "Yüz, göz ya da kulak", `agiz_bogaz` "Ağız, diş ya da boğaz". | Told sites with no option are filled as `diger` with a label from the body-site table (`fills:` fallback). After P1, switch the table's fallback codes to the new options. |
| P2 | `common.yaml` `pain_sites` | `aliases_tr` from the table's polite forms only ("sağ diz", "sağ dizim" → `sag_bacak` until P1; then `diz`). Vulgar and dialect forms stay in the code-only table (`unspoken:`), never in a signed alias. | Reader uses the table directly. |
| P3 | decision table / `told_derivations` | `_SITE_TO_LOCATION` adds `omuz→shoulder`, `diz→knee`, `el→hand_wrist`, `kalca→hip` (hip only after "eklem" from the hip drill-down). | The code-side bridge (`told_derivations.site_covers`) treats `pain_location` and `pain_sites` as one concept, but cannot fill one from the other for the missing codes. |

## 2. New items (panel M3, M4, M5; r10 C2, m1)

All draft text; B1, "siz" form, one question mark. Text identical to the gated drafts in
`apps/patient-web/src/i18n/*` `siteAsk` so the signed version can replace them one to one.

| # | Item | Type, tier | Text (tr) | Options |
|---|---|---|---|---|
| N1 | `complaint_site` (common) | multi_choice, T1 | "Bu şikâyetiniz vücudunuzun neresinde? Birden fazlasını seçebilirsiniz." `help_tr`: "Söylemesi zor bir yerse, listeden seçmeniz yeterli." `why_tr`: "Doktorunuzun sizi doğru değerlendirmesi için şikâyetin yerini bilmesi gerekiyor." | Baş ya da yüz / Ağız, diş ya da boğaz / Boyun / Göğüs / Karın / Sırt ya da bel / Kol, omuz ya da el / Bacak, diz ya da ayak / Kasık / Makat bölgesi / Cinsel bölge ya da idrar yolu / Bütün vücut / Başka bir yer |
| N2 | `abd_region` (module `abdominal`; dahiliye, gastroenteroloji, genel_cerrahi) | single_choice, T2 | "Karnınızın en çok neresi ağrıyor?" | Üst orta, midenin olduğu yer / Sağ üst / Sol üst / Göbek çevresi / Sağ alt / Sol alt / Alt orta, kasık üstü / Her yeri |
| N3 | `side` (common) | single_choice, T2 | "Hangi tarafta?" | Sağ / Sol / İki tarafta da |
| N4 | dermatoloji history | T2 | itch ("Kaşıntı var mı?"), spread ("Yayılıyor mu?"), contact or trigger exposure, similar complaints at home (r10 C2). Wording for the owner. | |

Activation: N1 when the story or a reply names rash, swelling, numbness or itch and no site is told (the
code's `site_pending` note already knows this); N2 when `pain_sites` includes `karin`; N3 for a limb,
ear, eye, groin, testis or flank site without a side (the code keeps a told side in the evidence today).
Once signed, the gated drafts (`ONVIZIT_SITE_ASK`) are retired and the engine asks N1–N3 as pack items.

## 3. Per-site follow-ups (panel §3)

Proposed new items, record-only unless marked RF. `[id]` = existing signed item to include in more packs.

- **Perianal / makat (GS lead; shared module keyed on `pain_sites`=`makat`, reachable from dahiliye and
  gastroenteroloji):** `perianal_bleeding` "Tuvalete çıkarken ya da sonrasında kan gördünüz mü?";
  `perianal_lump` "Makat bölgenizde şişlik ya da ele gelen bir kitle var mı?"; `perianal_fever` (YELLOW +
  staff note) "Bu bölgedeki şişlik ya da ağrıyla birlikte ateşiniz var mı?"; `perineal_spreading` (RED
  candidate) "Ağrı ve kızarıklık hızla cinsel bölgenize ya da kasığınıza doğru yayılıyor mu?";
  `pain_on_defecation` "Ağrınız tuvalete çıkarken mi artıyor?"; include `[digestive_symptoms]`,
  `[weight_loss]` in genel_cerrahi.
- **Coccyx:** `sacral_discharge` "Kuyruk sokumunuzdan akıntı geliyor mu?"; `perianal_lump` reworded
  "Kuyruk sokumunuzda şişlik var mı?".
- **Chest:** `pain_breath_press` (T2) "Ağrınız derin nefes alınca ya da üzerine bastırınca artıyor mu?".
- **Abdomen:** `no_gas_stool` (RF candidate) "Gaz ya da dışkı çıkaramıyor musunuz?"; `[syncope]` with
  abdominal pain (§4).
- **Groin:** `groin_lump` "Kasığınızda ele gelen bir şişlik var mı?"; `lump_reducible` "Bu şişlik yatınca
  ya da bastırınca kayboluyor mu?"; `lump_stuck_painful` (RF) "Şişlik sertleşti, çok ağrıyor ve geri
  girmiyor mu?".
- **Male genital:** `testis_swelling` "Testislerinizde şişlik var mı?"; `urethral_discharge` "İdrar
  yolunuzdan akıntı geliyor mu?".
- **Female genital:** `vaginal_bleeding_unusual` "Adet döneminiz dışında kanamanız oluyor mu?";
  `vaginal_discharge` "Alışılmışın dışında bir akıntınız var mı?".
- **Urinary / flank:** `haematuria` "İdrarınızda kan ya da kırmızı renk gördünüz mü?"; `flank_colic`
  "Ağrınız dalga dalga, çok şiddetli gelip gidiyor mu?".
- **Head:** `head_injury` "Başınızı çarptınız ya da düştünüz mü?".
- **Neck:** `arm_tingling` "Ağrı kolunuza doğru yayılıyor ya da kolunuzda uyuşma yapıyor mu?".
- **Throat:** `trismus` "Ağzınızı açmakta zorlanıyor musunuz?"; `voice_change` "Sesiniz boğuklaştı ya da
  değişti mi?".
- **Ear (adults):** `ear_discharge_adult` "Kulağınızdan akıntı geliyor mu?"; `sudden_hearing_loss`
  (YELLOW) "Bir kulağınızda birden işitme kaybı oldu mu?".
- **Eye:** `eye_injury` "Gözünüze bir şey çarptı ya da kaçtı mı?".
- **Teeth:** `dental_swelling` "Dişinizin çevresinde ya da yüzünüzde şişlik var mı?".
- **Leg:** `calf_one_sided` "Tek baldırınızda şişlik, kızarıklık ve ağrı var mı?" (+ `[breathless_at_rest]`
  if yes); `foot_wound` "Ayağınızda iyileşmeyen bir yara var mı?" (with `[diabetes]`).
- **Skin:** `rash_spreading_hot` "Kızarıklık sıcak, ağrılı ve hızla yayılıyor mu?"; with a told new rash
  and a drug the patient is allergic to, ask `[dermatoloji.sudden_face_swelling]` in any department (r10).
- **Surgical site:** `wound_redness_fever` (YELLOW + staff note) "Ameliyat yerinizde kızarıklık, akıntı ya
  da ateş var mı?".

## 4. Cross-department red-flag gaps (panel §6)

Principle: the site table never lowers urgency; a site only adds eligible red flags.

| Gap | Today | Proposal |
|---|---|---|
| Chest pain cues (`sikis`, `baski`, `agirlik`, `terle`, `nefes`, `bayil`) outside kardiyoloji | `chest_pain_present` and its RF only in kardiyoloji | A small `common_sites` pack (or staff-only alert) opened by site + cue in any department. |
| Tearing chest or back pain | only kalp_damar_cerrahisi | Same `common_sites` include. |
| Worst / sudden headache | only noroloji, beyin_cerrahisi (rev 11 adds thunderclap) | Same include, keyed on a head site + `birden`/`hayatimin en`. |
| Testis + pain (torsion) | only uroloji, gated by `sex` | Staff alert on a testis site + pain anywhere (genel_cerrahi, pediatri). The code reads `tasak*` etc. as a site word; it is never shown. |
| Abdominal / groin pain + fainting | `syncope` only in kardiyoloji | New staff alert (ectopic, aneurysm). |
| Saddle numbness without back pain | `saddle_anaesthesia`, `bladder_bowel_change` open only via `pain_location`=back | Open them from the perineal site + numbness too. |
| Ambiguous "boğrum", "midem" | chest screen may close after a non-chest pick | Keep the chest screen eligible after either pick. |
| A red-flag site filled as `diger` | the stopgap can leave a chest/testis/perineal site silent | After P1 no red-flag site maps to `diger`; until then staff see the neutral label and the quote (`site_words_tr`). |

## 5. Restatement and premise wording (panel §5; r10)

- `restate_noted` "Evet, {said} olduğunu not almıştım.", `restate_return` "Şimdi şu soruyu soruyorum:",
  `restate_plain` "Anladım, teşekkürler." are drafts in patient-web i18n (`siteAsk`), used only with
  `ONVIZIT_SITE_ASK`. Once signed, move them next to `correction_ack` in the signed phrases.
- r10: when a premise skip is refused for a red flag, a premise-free prefix such as "Bel ağrınız olmasa da
  sormamız gerekiyor:" (wording for the owner).

## 6. After signing

1. Apply P1–P3 and N1–N3 in a pack revision after rev 11; re-sign.
2. In `content/lexicon/body_sites_tr.yaml` switch fallback `diger` fills to the new codes and bump the
   version; sign it with the pack (the table is draft 0.2.0 now).
3. Retire the drafts behind `ONVIZIT_SITE_ASK` and the `site_first` ranker lift in favour of pack
   precedence that puts `pain_sites`/`complaint_site` first when no site is known.
4. Re-run `evals/datasets/localise_tr.yaml` (`loc-01`–`loc-16`) and update `loc-10` (`diger` → `makat`).
