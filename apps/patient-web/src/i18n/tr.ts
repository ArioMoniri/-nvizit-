import type { Widen } from "./widen";

/**
 * Source dictionary: all booth UI strings (Turkish, B1, "siz" form), in the voice of a kind, experienced nurse:
 * short, everyday spoken Turkish. No diagnosis or treatment language.
 * Scripted clinical questions and RED scripts are NOT here: they come verbatim from the server.
 * Staff-only groups (STAFF_KEYS) stay Turkish in every session; the rest is translated in en/ar/ru.
 */
/** Turkish question particle by the name's last vowel ("Parol mu?", "Astım mı?", "Aspirin mi?"). */
function particleTr(name: string): string {
  const last = name.toLocaleLowerCase("tr").match(/[aeıioöuü]/g)?.at(-1);
  return last === "a" || last === "ı" ? "mı" : last === "o" || last === "u" ? "mu" : last === "ö" || last === "ü" ? "mü" : "mi";
}

export const tr = {
  platform: "Önvizit",
  common: {
    continue: "Devam",
    retry: "Tekrar deneyin",
    loading: "Yükleniyor",
    save: "Kaydet",
    cancel: "Vazgeç",
    tired: "Yoruldum, bitir",
    tiredConfirmTitle: "Şimdi bitirmek ister misiniz?",
    tiredConfirmBody: "Tabii, bitirebiliriz. Güvenliğiniz için birkaç önemli soruyu yine de sormam gerekebilir.",
    tiredConfirmYes: "Evet, bitirelim",
    tiredConfirmNo: "Devam edelim",
    errorGeneric: "Küçük bir aksaklık oldu. Merak etmeyin, bilgileriniz kaybolmadı.",
    errorNetwork: "Bağlantı koptu. Merak etmeyin, bilgileriniz kaybolmadı.",
    notFound: "Bu sayfa bulunamadı.",
    sessionExpired: "Görüşmenin süresi doldu. Lütfen görevliye haber verin.",
  },
  language: {
    label: "Dil",
  },
  /** The conversation page: everything between consent and the summary. */
  chat: {
    assistant: "Önvizit",
    you: "Siz",
    log: "Görüşmemiz",
    typing: "Önvizit yazıyor",
    /**
     * Assistant phrases; `GET /booth/phrases` overrides them when the api has them. Same keys as the api.
     * `confirm_prefix` starts a read-back ("Yani … , doğru mu?").
     */
    phrases: {
      greeting: "Merhaba, hoş geldiniz. Ben Önvizit. Muayeneden önce sizinle kısaca konuşacağım.",
      how_it_works: "Önce sizi buraya neyin getirdiğini kendi sözlerinizle anlatın. Sonra birkaç kısa soru soracağım. En sonda konuştuklarımızın özetine birlikte bakacağız.",
      voice_or_type: "İsterseniz konuşun, isterseniz yazın. İkisini bir arada da kullanabilirsiniz. Konuşmak için mikrofona dokunmanız yeterli.",
      narrative_prompt: "Bugün sizi buraya ne getirdi? Ne zaman başladı, neler hissediyorsunuz, anlatır mısınız?",
      ack_short_1: "Teşekkür ederim, not aldım.",
      ack_short_2: "Anladım, teşekkürler.",
      ack_short_3: "Tamam, yazdım.",
      transition_questions: "Şimdi birkaç kısa soru soracağım. Bilmediğiniz bir şey olursa “bilmiyorum” demeniz yeterli.",
      clarify: "Kusura bakmayın, tam anlayamadım. Biraz daha anlatır mısınız? İsterseniz aşağıdakilerden birine de dokunabilirsiniz.",
      confirm_prefix: "Yani",
      closing: "Teşekkür ederim. Geçmiş olsun.",
      summary_intro: "Konuştuklarımızı sizin için özetledim. Bir bakın, yanlış bir şey varsa birlikte düzeltelim.",
      fatigue_ok: "Tabii, hemen bitiriyoruz. Sadece birkaç önemli soru kaldı.",
      staff_coming: "Bir görevli birazdan size yardım edecek.",
      /** Live booth correction (2026-12-12): the patient says the question's premise is wrong. `{said}`: signed labels only. */
      correction_ack: "Haklısınız, kusura bakmayın.",
      correction_noted: "{said} olarak not aldım.",
      correction_skip: "Bu soruyu geçiyorum.",
      correction_still_ask: "Yine de güvenliğiniz için bu soruyu yanıtlamanızı rica ediyorum.",
      /** Pack revision 20 (sign-off item 11): said once before the first RED-core question. */
      red_core_bridge: "Görevli gelene kadar size birkaç kısa soru soracağım. Cevaplarınız size daha hızlı yardım edilmesini sağlar. İstemezseniz durabilirsiniz.",
      /** Pack revision 22 (sign-off item SC7): the bridge in a relative's session. */
      red_core_bridge_proxy: "Görevli gelene kadar hasta hakkında birkaç kısa soru soracağım. Cevaplarınız hastaya daha hızlı yardım edilmesini sağlar. İstemezseniz durabilirsiniz.",
      /** Pack revision 23 (extra O-1): said once before the first question of the family block. */
      family_bridge: "Son olarak ailenizle ilgili birkaç kısa soru soracağım.",
      // Owner decisions 103, 104: the caption while Vela, off screen, says a line (signed phrase; shown only).
      offscreen_asks: "{name} soruyor",
      /** Hearing (`hearing.prompts`): Viva could not hear the patient well. Signed 2026-12-23, clinician role, owner decision 162 (content/phrases/SIGNOFF.md). */
      hearing_far: "Sizi tam duyamadım, biraz daha yakından konuşur musunuz?",
      hearing_close: "Sesiniz biraz yüksek geliyor, biraz daha geriden konuşur musunuz?",
      hearing_noisy: "Ortam biraz gürültülü. Biraz daha yakından konuşur musunuz?",
      hearing_unclear: "Sizi tam anlayamadım, bir kez daha söyler misiniz?",
      // Owner addendum 2026-12-22 (item 7): Vela introduces herself in the opening, voice only. Signed 2026-12-23 as
      // drafted, clinician role, owner decision 162 (content/phrases/SIGNOFF.md); the api serves the same phrase.
      vela_intro: "Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız.",
      /** Pack revision 20 (sign-off item 10): the endings of a yes/no read-back, after `confirm_prefix` and the item's signed label. */
      confirm_absent_ending: "yok, doğru mu?",
      confirm_present_ending: "var, doğru mu?",
    },
    /** Instead of `voice_or_type` when the patient did not agree to voice. */
    typeOnly: "Cevaplarınızı aşağıdaki kutuya yazabilirsiniz. Kısa cümleler yeterli.",
    resume: "Kaldığımız yerden devam edelim.",
    /** Said and shown before the opening question. */
    notEmergency: "Bu bir acil yardım hattı değil. Kendinizi çok kötü hissederseniz hemen bir görevliye söyleyin.",
    narrativeExamples: "Örneğin şöyle diyebilirsiniz: “Üç gündür başım ağrıyor.” ya da “Dün akşamdan beri ateşim var.”",
    deptBooked: (name: string) => `Randevunuz ${name} bölümüne görünüyor. Bugün buraya mı geldiniz?`,
    deptChoose: "Bugün hangi bölüme geldiniz? Aşağıdan seçebilirsiniz.",
    deptYes: "Evet, buraya geldim",
    deptOther: "Başka bir bölüme geldim",
    deptPick: "Aşağıdan bölümünüze dokunur musunuz?",
    deptList: "Bölümler",
    deptSearch: "Bölümünüzü arayın",
    deptNone: "Bu adla bir bölüm bulamadık. Başka türlü yazmayı deneyebilir ya da görevliye sorabilirsiniz.",
    deptClear: "Aramayı temizle",
    deptCount: (n: number) => `${n} bölüm bulundu`,
    deptBookedTag: "Randevunuz",
    factYes: "Evet, doğru",
    factNotSaid: "Bunu söylemedim",
    factFixPrompt: "Tabii. Doğrusunu yazabilir ya da söyleyebilirsiniz.",
    confirmAnswer: (prefix: string, answer: string) => `${prefix} ${answer}, doğru mu?`,
    confirmNo: "Hayır, düzelteyim",
    yourWords: (quote: string) => `Sizin sözleriniz: “${quote}”`,
    fix: "Düzelt",
    fixLabel: (label: string) => `${label}: düzelt`,
    fixLater: "Tabii. Sorular bitince özette bu cevabı birlikte düzelteceğiz.",
    fixMarked: "Özette düzelteceğiz",
    fixReopen: "Tabii, bu cevabı birlikte düzeltelim.",
    fixCancel: "Vazgeç",
    fixDone: "Düzelttim, teşekkür ederim.",
    fixBack: "Kaldığımız yerden devam edelim.",
    fixed: "Düzeltildi",
    replay: "Tekrar dinle",
    stopSpeaking: "Sesi durdur",
    help: "Bu ne demek?",
    fewLeft: "Birkaç soru kaldı",
    /** Pack revision 15 (sign-off item 18), signed 2026-12-14: the answer to "kaç soru kaldı?". */
    remaining: (n: number) => `Yaklaşık ${n} soru kaldı.`,
    retry: "Tabii. Nasıl söylemek istersiniz?",
    choose: "Hangisini demek istediniz?",
    examples: "Örneğin",
    yes: "Evet",
    no: "Hayır",
    unknown: "Bilmiyorum",
    skip: "Bu soruyu geçeyim",
    done: "Tamam",
    more: "Diğer seçenekler",
    // Hotfix H2 (owner decision 2026-12-26): the bar names how many options it hides. Signed by C-MED, accepted by the owner (the ⌄ is the bar's icon).
    moreCount: (n: number) => `Diğer seçenekler: ${n} tane daha`,
    chooseAll: "Birden fazlasını seçebilirsiniz. Bitince “Tamam”a dokunun.",
    numberHint: "Sayıyı yazabilir ya da söyleyebilirsiniz.",
    dontRemember: "Hatırlamıyorum",
    today: "Bugün",
    ago: (span: string) => `${span} önce`,
    units: {
      day: (n: string) => `${n} gün`,
      week: (n: string) => `${n} hafta`,
      month: (n: string) => `${n} ay`,
      year: (n: string) => `${n} yıl`,
    },
    onsetExamples: ["Bugün", "2 gün önce", "1 hafta önce", "Aylardır"],
    scaleLabels: { low: "Hiç yok", mid: "Orta", high: "Dayanılmaz" },
    stepperLess: "Bir azalt",
    stepperMore: "Bir artır",
    datePick: "Takvimden seçin",
    noted: (label: string) => `Not aldım: ${label}`,
    notedPlain: "Not aldım",
    numberRange: (min: string, max: string) => `Bu soru için ${min} ile ${max} arasında bir sayı bekliyorum. Bir daha bakar mısınız?`,
    composer: {
      label: "Mesajınız",
      placeholder: "Konuşun veya yazın…",
      placeholderTyped: "Buraya yazın",
      send: "Gönder",
      mic: "Konuşarak cevap ver",
      micStop: "Konuşmayı bitir",
      review: "Söylediklerinizi kontrol edin, sonra gönderin.",
      clear: "Sil",
      listening: "Dinliyorum",
      connecting: "Mikrofon açılıyor",
      micDenied: "Mikrofona ulaşamadım. Yazarak devam edebilirsiniz.",
      sttFailed: "Sesinizi şu an yazıya çeviremiyorum. Yazarak devam edebilirsiniz.",
    },
    speaker: "Sesli okuma",
    progress: "İlerleme",
    sections: { story: "Anlatım", questions: "Sorular", summary: "Özet" },
    sectionDone: "tamamlandı",
    sectionNow: "şu an",
    cheer: {
      half: "Yarıyı geçtik, teşekkür ederim.",
      almost: "Az kaldı, birkaç soru daha.",
    },
  },
  /**
   * The live "Topladığımız bilgiler" panel beside the conversation (display only, never triage).
   * Signed with its tr/en/ar/ru translations: content/packs/SIGNOFF.md, revision 7.
   */
  collected: {
    title: "Topladığımız bilgiler",
    progress: (done: number, total: number) => `${done}/${total} tamamlandı`,
    status: {
      done: "Tamamlandı",
      to_check: "Kontrol edilecek",
      asking: "Şimdi soruluyor",
      upcoming: "Sırada",
      skipped: "Atlandı",
    },
    fix: "Düzelt",
    fixLabel: (label: string) => `${label}: düzelt`,
    readOnly: "Bunu özet ekranında düzeltebilirsiniz.",
    open: "Topladığımız bilgileri göster",
    close: "Kapat",
    empty: "Anlattıklarınız burada görünecek.",
    announce: (labels: string) => `Tamamlandı: ${labels}`,
  },
  /** The live panel's change marks (struck, added, corrected, "+N daha"), also used by the stage view's summary.
   * Signed 2026-12-19, product owner (product wording; owner decision 80). */
  collectedLive: {
    notNeeded: "Gerek kalmadı",
    coveredBy: (label: string) => `“${label}” yanıtınız bunu kapsıyor`,
    addedBecause: "Söyledikleriniz nedeniyle eklendi",
    previous: "Önceki yanıt",
    more: (n: number) => `+${n} daha`,
    fewer: "Daha az göster",
    announceAdded: (labels: string) => `Listeye eklendi: ${labels}`,
    announceNotNeeded: (labels: string) => `Gerek kalmadı: ${labels}`,
  },
  /** Chat interview extras: recording capsule, "Başka bir şey" chip, "Neden soruyoruz?", header count. */
  chatx: {
    recording: "Ses kaydı",
    cancelRecording: "Kaydı iptal et",
    elapsed: "Kayıt süresi",
    somethingElse: "Başka bir şey",
    whyAsk: "Neden soruyoruz?",
    /** Scroll the conversation back to its newest message. */
    latest: "En yeni mesaja git",
    /** The voice orb's state, announced politely (never the words being said). */
    orb: { idle: "Hazır", listening: "Sizi dinliyorum", thinking: "Düşünüyorum", speaking: "Konuşuyorum" },
    orbStop: "Konuşmayı durdur",
    orbHint: "Durdurmak için dokunun",
    /** The model is still starting: a calm hold; the patient may already begin the story. */
    hold: {
      title: "Sizin için hazırlanıyoruz…",
      eta: (min: number) => (min <= 1 ? "Yaklaşık 1 dakika" : `Yaklaşık ${min} dakika`),
      etaSoon: "Birazdan hazırız",
      body: "Bu arada isterseniz bugün sizi buraya getiren şeyi anlatmaya başlayabilirsiniz. Konuşabilir ya da yazabilirsiniz; söyledikleriniz kaybolmaz.",
      queued: "Not aldım. Hazır olur olmaz devam edeceğiz.",
    },
  },
  /** Words that read as yes/no/unknown in the patient's own words (lower case, whole words); only offered for confirmation. */
  voice: {
    yes: ["evet", "var", "oldu", "olur"],
    no: ["hayır", "hayir", "yok", "olmadı", "değil"],
    unknown: ["bilmiyorum", "emin değilim", "hatırlamıyorum"],
    notUnderstood: ["anlamadım", "anlamadim", "tekrar"],
  },
  idle: {
    title: "Hâlâ burada mısınız?",
    body: (s: number) => `Devam etmek isterseniz “Devam ediyorum”a dokunun. Yoksa ${s} saniye sonra görüşme kapanacak ve bilgileriniz ekrandan silinecek.`,
    stay: "Devam ediyorum",
    notMe: "Ben değilim / yeni hasta",
  },
  textSize: {
    label: "Yazıyı büyüt",
    smaller: "Yazıyı küçült",
    group: "Yazı boyutu",
    // İmzalı (sahip kararı 129): yazı ile resimleri birlikte büyüten denetim; döşeme düzeni bunu kullanana dek boşta.
    both: {
      group: "Yazı ve resim boyutu",
      smaller: "Yazıları ve resimleri küçültün",
      larger: "Yazıları ve resimleri büyütün",
      // Sahip onayı (karar 132, 2026-12-22): üç kademenin adı, çubukların altında.
      names: ["Normal", "Büyük", "En büyük"],
    },
  },
  // Konuşma hızı (RB-31): beş kademe, en yavaştan en hızlıya; ortadaki varsayılan (1,2x).
  speechRate: {
    group: "Konuşma hızı",
    slower: "Daha yavaş konuş",
    faster: "Daha hızlı konuş",
    names: ["Yavaş", "Sakin", "Önerilen", "Hızlı", "Çok hızlı"],
  },
  signin: {
    meta: "Ön görüşme noktası",
    title: "Hoş geldiniz",
    body: "Görevli girişi yapıldıktan sonra muayeneden önce kısa bir ön görüşme yapacağız.",
    button: "Görevli girişi",
    failed: "Giriş tamamlanamadı. Lütfen tekrar deneyin.",
    unavailable: "Giriş servisine şu anda ulaşılamıyor. Lütfen biraz sonra tekrar deneyin.",
    expired: "Giriş süresi doldu. Lütfen tekrar deneyin.",
  },
  identity: {
    title: "Hasta bilgileri",
    staffGreeting: (name: string) => (name ? `Görevli: ${name}` : "Görevli girişi yapıldı"),
    firstName: "Ad",
    lastName: "Soyad",
    protocolNo: "Protokol numarası",
    required: "Bu alan gerekli.",
    start: "Oturumu başlat",
    starting: "Başlatılıyor",
    signOut: "Çıkış yap",
    protocolDigits: "Protokol numarası yalnızca rakamlardan oluşmalı.",
    handOverNote: "Oturumu başlattıktan sonra ekranı hastaya verin. Hasta onay ekranını kendisi okuyup işaretleyecek.",
    language: "Hastanın dili",
    draft: "taslak çeviri",
    department: "Randevu bölümü",
    departmentHint: "İsteğe bağlı. Seçerseniz hasta yalnızca bu bölümü onaylar; boş bırakırsanız hasta kendisi seçer.",
    departmentSearch: "Bölüm ara",
    departmentNone: "Bu adla bir bölüm yok. Başka türlü yazmayı deneyin.",
    departmentClear: "Aramayı temizle",
    departmentCount: (n: number) => `${n} bölüm bulundu`,
    departmentUnset: "Seçimi kaldır",
  },
  /** Patient intro before consent: how the talk goes, in three short steps. Greeting by hospital clock, never by name. */
  intro: {
    label: "Ön görüşme nasıl ilerler?",
    // "İyi geceler" is a goodbye in Turkish: late at night the booth simply welcomes.
    greeting: { morning: "Günaydın", day: "İyi günler", evening: "İyi akşamlar", night: "Hoş geldiniz" },
    step: (n: number, total: number) => `Adım ${n} / ${total}`,
    s1: {
      title: (greeting: string) => `${greeting}.\nBirlikte kısa bir ön görüşme yapacağız.`,
      body: "Muayeneden önce sizi dinleyip yanıtlarınızla kısa bir özet hazırlıyoruz. Birkaç dakika sürer. Bu bir muayene değildir, tanı koymaz.",
    },
    s2: {
      title: "Konuşarak ya da yazarak anlatın.",
      body: "Mikrofona dokunup her zamanki gibi konuşabilirsiniz. Yazmak isterseniz klavye de var. Bir sonraki ekranda sesli yanıt için izninizi soracağız.",
    },
    s3: {
      title: "Sonunda birlikte kontrol edeceğiz.",
      body: "Özetinizi okuyup onaylayacak, sonra imzalayacaksınız. Bilgileriniz görüşme bitince bu ekrandan silinir.",
    },
    listen: "Dinle",
    stopListen: "Sesi durdur",
    next: "İleri",
    back: "Geri",
    start: "Başlayalım",
    skip: "Hemen başla",
  },
  /**
   * Legal texts that depend on what the deployment does: the KVKK notice, the consent hints and the research
   * screen. The booth picks the variant from the server's profile (ONVIZIT_DEPLOYMENT: the BFF context in the
   * cloud, `GET /booth/presentation` on the pod), never from anything the patient chooses: `legalFor(t, d)` in
   * src/i18n/legal.ts. LEGAL_FACTS there says what each profile does, with the code that does it, and
   * tests/unit/legal.test.ts checks every shown text against it.
   * Signed by the owner, as drafted: owner decision 149 (2026-12-22; issue #271 items 4 and 5, PR #322). On the pod the AI consent
   * gates the model only; speech is the hospital's own (`speechAllowed`, `consent.speech_needs_ai`).
   */
  legal: {
    cloud: {
      // Signed: owner decision 149 (2026-12-22), every variant as drafted for #322 (issue #271 items 4 and 5).
      signoff: { by: "owner", role: "owner", at: "2026-12-22", decision: "149", review: "" },
      consent: {
        short: [
          "Yanıtlarınızla bir özet hazırlanır. Özet Önvizit'te saklanır; size ve hastanenin görevlilerine gösterilir, başka bir sisteme gönderilmez.",
          "Bu ön görüşme bir muayene değildir ve tanı koymaz.",
        ],
        text: [
          "Bilgileriniz 6698 sayılı Kişisel Verilerin Korunması Kanunu (KVKK) kapsamında, hastanenin veri sorumluluğunda işlenir.",
          "Adınız, soyadınız ve protokol numaranız şifrelenerek saklanır. Yanıtlarınız ve özetiniz Önvizit'te güvenle saklanır.",
          "Akıllı asistana onay verirseniz, adınız ve sizi tanıtan bilgiler metinden çıkarılır. Kimliğiniz gizlenmiş metin, yurt dışındaki bir yapay zekâ hizmetinde işlenir.",
          "Sesli yanıt vermeyi seçerseniz sesiniz, yazıya çevrilmek için yurt dışındaki bir hizmete gönderilir; bunun için akıllı asistan onayı da gerekir. Onay vermezseniz ekrana dokunarak ve yazarak devam edersiniz.",
          "Onaylarınızı istediğiniz zaman geri alabilirsiniz. Bunun ve KVKK'nın 11. maddesindeki haklarınız için hastanenin hasta hakları birimine başvurabilirsiniz.",
        ],
        scopeHealthHint: "Yanıtlarınızla bir özet hazırlanır. Özet Önvizit'te güvenle saklanır ve hastanenin görevlilerine gösterilir. Başka bir sisteme gönderilmez. Ön görüşmeye devam etmek için bu onay gerekli.",
        scopeAiHint: "Adınız ve sizi tanıtan bilgiler çıkarılır. Kimliğiniz gizlenmiş metin, yurt dışındaki bir yapay zekâ hizmetinde işlenir. Sesli yanıt için bu onay da gerekir. Onay vermezseniz ön görüşme akıllı asistan olmadan aynı şekilde devam eder.",
        scopeVoiceHint: "İsteğe bağlı. Sesiniz, yazıya çevrilmek için yurt dışındaki bir hizmete gönderilir. Konuşma kaydınız en geç 24 saat içinde silinir; araştırmaya katılırsanız yalnızca sesi değiştirilmiş, tanınmayan bir kopyası saklanır. Özeti sesli okursanız bu okuma kaydı imzalı özetinizle birlikte saklanır. Onay vermezseniz dokunarak ve yazarak devam edersiniz.",
        scopeNames: {
          health_data_processing: "Sağlık bilgilerinin ön görüşme özeti için işlenmesi",
          ai_processing_cross_border: "Akıllı asistan (kimliği gizlenmiş metin, yurt dışında işlenir)",
          voice_recording: "Sesli yanıt ve ses kaydı",
          research: "Bilimsel araştırma",
        },
      },
      research: {
        details: [
          "Görüşmenizin kimliği gizlenmiş bir kopyası araştırma için saklanır.",
          "Metinden adınız, kimlik numaranız ve protokol numaranız çıkarılır.",
          "Ses kaydınız, tanınmamanız için yapay bir sese dönüştürülür.",
          "Bu kopya kimliğinizle ilişkilendirilmez.",
          "Size göstereceğimiz kodla istediğiniz zaman katılımınızı geri çekebilirsiniz.",
        ],
        consent: "Kimliğim gizlenmiş bir kopyanın araştırma için saklanmasını kabul ediyorum.",
        passageConsentHint: "İsteğe bağlıdır. Herkesin okuduğu, yaklaşık 30 saniyelik günlük bir metindir. Sesiniz yapay bir sese dönüştürülür, kayıt kimliğinizle ilişkilendirilmez ve aynı kodla geri çekilebilir. Okumamanız bakımınızı etkilemez.",
      },
    },
    onprem: {
      // Signed: owner decision 149 (2026-12-22), as drafted for #322; decision 154 amends it: the AI hint drops
      // "Sesli yanıt için bu onay da gerekir" (on the pod speech needs no AI consent).
      signoff: { by: "owner", role: "owner", at: "2026-12-22", decision: "149, 154", review: "" },
      consent: {
        short: [
          "Yanıtlarınızla bir ön görüşme özeti hazırlanır ve doktorunuza iletilir.",
          "Bilgileriniz hastanenin kendi sunucularında işlenir ve saklanır; hastane dışına gönderilmez.",
          "Bu ön görüşme bir muayene değildir ve tanı koymaz.",
        ],
        text: [
          "Bilgileriniz 6698 sayılı Kişisel Verilerin Korunması Kanunu (KVKK) kapsamında, hastanenin veri sorumluluğunda işlenir.",
          "T.C. kimlik numaranızla hastanenin randevu sisteminden randevunuz bulunur. Sorular, hastane kayıtlarınızdaki önceki bilgilere göre de hazırlanabilir.",
          "Yanıtlarınız, anlattıklarınızın özeti ve doktorunuz için hazırlanan not hastanenin sunucusunda saklanır ve hastanenin sistemiyle doktorunuza iletilir. Görüşme yarıda kalırsa o ana kadarki yanıtlarınız da iletilebilir.",
          "Bu bilgileri hastanede yalnızca yetkili çalışanlar görebilir. Bilgileriniz, hastanenin saklama ve imha politikasına göre saklanır.",
          "Akıllı asistana onay verirseniz yanıtlarınız, hastanenin kendi sunucusunda çalışan bir yapay zekâ ile okunur. Adınız ve sizi tanıtan bilgiler önce metinden çıkarılır.",
          "Sesli yanıt vermeyi seçerseniz sesiniz hastanenin sunucusunda yazıya çevrilir. Onay vermezseniz ekrana dokunarak ve yazarak devam edersiniz.",
          "Onaylarınızı istediğiniz zaman geri alabilirsiniz. Bunun ve KVKK'nın 11. maddesindeki haklarınız için hastanenin hasta hakları birimine başvurabilirsiniz.",
        ],
        scopeHealthHint: "Yanıtlarınızla bir özet hazırlanır. Özet hastanenin sunucusunda saklanır ve doktorunuza iletilir. Ön görüşmeye devam etmek için bu onay gerekli.",
        scopeAiHint: "Yapay zekâ hastanenin kendi sunucusunda çalışır; adınız ve sizi tanıtan bilgiler metinden çıkarılır. Onay vermezseniz ön görüşme akıllı asistan olmadan aynı şekilde devam eder.",
        scopeVoiceHint: "İsteğe bağlı. Sesiniz hastanenin sunucusunda yazıya çevrilir. Ses kaydınız yalnızca araştırmaya katılırsanız saklanır; katılmazsanız en geç 24 saat içinde silinir. Onay vermezseniz dokunarak ve yazarak devam edersiniz.",
        scopeNames: {
          health_data_processing: "Sağlık bilgilerinin ön görüşme özeti için işlenmesi",
          ai_processing_cross_border: "Akıllı asistan (hastanenin kendi sunucusunda)",
          voice_recording: "Sesli yanıt ve ses kaydı",
          research: "Bilimsel araştırma",
        },
      },
      research: {
        details: [
          // Owner decision 163 (2026-12-23): the reading data (how long the patient takes to read the texts) is named.
          "Görüşmenizin bir kopyası ve metinleri okuma süreniz gibi ekran kullanım bilgileriniz araştırma için hastanenin sunucusunda saklanır.",
          "Metinden adınız, kimlik numaranız ve protokol numaranız çıkarılır.",
          "Ses kaydınız değiştirilmeden, kendi sesinizle saklanır.",
          "Bu kopya kimliğinizle ilişkilendirilmez ve araştırma için belirlenen süre dolunca silinir.",
          "Size göstereceğimiz kodla istediğiniz zaman katılımınızı geri çekebilirsiniz.",
        ],
        consent: "Kimliğimle ilişkilendirilmeyen bir kopyanın araştırma için saklanmasını kabul ediyorum.",
        passageConsentHint: "İsteğe bağlıdır. Herkesin okuduğu, yaklaşık 30 saniyelik günlük bir metindir. Kayıt kendi sesinizle saklanır, kimliğinizle ilişkilendirilmez ve aynı kodla geri çekilebilir. Okumamanız bakımınızı etkilemez.",
        /**
         * The research screen's text as signed (`researchText("onprem", t)`): the sign-off by role and the sha256 of
         * exactly that text, from `researchTextSha256` (src/lib/consentText.ts; never by hand). The booth offers
         * "Katılıyorum" only while the text it shows hashes to `approved_sha256`, so an unsigned edit is refused.
         * Revision of owner decision 163 (2026-12-23): the first line names the reading data.
         */
        revision: {
          signoff: { role: "clinician", at: "2026-12-23", decision: "163", review: "" },
          approved_sha256: "c12dad3342b5618667ec65ea0079356e4c84d5175265b8e1cc7685a4dcca52c3",
        },
      },
    },
  },
  consent: {
    meta: "Başlamadan önce",
    title: "Bilgilendirme ve onay",
    intro: "Yanıtlarınızla size bir ön görüşme özeti hazırlarız. Aşağıdaki onayları tek tek okuyup seçin. Hiçbiri önceden seçili değildir.",
    readFull: "Tamamını oku",
    hideFull: "Metni kısalt",
    textTitle: "Kişisel Verilerin Korunması Hakkında Aydınlatma Metni",
    scopeHealth: "Sağlık bilgilerimin ön görüşme özetim için işlenmesini onaylıyorum.",
    scopeAi: "Akıllı asistanın kullanılmasını onaylıyorum.",
    scopeVoice: "Sesli yanıt vermek ve sesimin kaydedilmesini istiyorum.",
    scopeResearch: "Bilgilerimin kimliğim gizlenerek bilimsel araştırmada kullanılmasına izin veriyorum.",
    scopeResearchHint: "İsteğe bağlı. Katılmamanız bakımınızı etkilemez.",
    accept: "Devam et",
    granted: "Verdiğiniz onaylar",
  },
  /**
   * RB-47 (owner decision 75): who answers in a paediatric visit, child mode and the parent check.
   * NOT SIGNED: drafts awaiting clinician review and a sign-off in content/packs/SIGNOFF.md.
   */
  child: {
    choiceTitle: "Soruları kim yanıtlayacak?",
    choiceLead: "İstediğiniz zaman değiştirebilirsiniz.",
    parent: "Ebeveyn",
    parentHint: "Çocuğum adına ben yanıtlayacağım",
    child: "Çocuk",
    childHint: "Soruları kendim yanıtlayacağım",
    switchTo: { parent: "Ebeveyn devam etsin", child: "Çocuk devam etsin" },
    switched: { parent: "Tamam, bundan sonra ebeveyn yanıtlıyor.", child: "Tamam, bundan sonra çocuk yanıtlıyor." },
    starPath: (done: number, total: number) => `İlerleme: ${total} yıldızdan ${done} tanesi tamam`,
    sectionDone: { title: "Sorular bitti", body: "Çok iyi gidiyorsun." },
    parentCheck: {
      title: "Ebeveyn kontrolü",
      lead: "Çocuğunuzun bu yanıtlarını lütfen siz kontrol edin. Yanlış olan varsa aşağıdaki özetten düzeltebilirsiniz.",
      confirm: "Kontrol ettim, doğru",
      pending: "Önce ebeveyn kontrolü gerekiyor.",
    },
  },
  /**
   * T.C. entry and lookup outcomes, and microphone faults (on-site report, items 1 and 2).
   * Signed 2026-12-23 as drafted, clinician role, owner decision 162 (docs/review/signoff-162-tc-mic.md);
   * `tc.masked` and `mic.noSpeech`, which were not on that list, signed by owner decision 166 the same day.
   */
  boothErrors: {
    tc: {
      short: { title: "Numara eksik", body: (n: number) => `11 hanenin ${n} tanesini girdiniz; kalan haneleri tuşlayın.` },
      checksum: { title: "Numara hatalı görünüyor", body: "Kimlik kartınıza bakarak numarayı kontrol edin ve düzeltin." },
      notFound: { title: "Bugün için randevu bulunamadı", body: "Numaranızı kontrol edin; doğruysa görevliye başvurun." },
      rateLimited: { title: "Lütfen biraz bekleyin", body: (s: number) => `Kısa sürede çok deneme yapıldı; ${s} saniye sonra yeniden deneyebilirsiniz.` },
      network: { title: "Bağlantı kurulamadı", body: "Lütfen tekrar deneyin; sorun sürerse görevliye başvurun." },
      server: { title: "Randevunuza şu anda bakılamıyor", body: "Birazdan tekrar deneyin; sorun sürerse görevliye başvurun." },
      kiosk: { title: "Bu ekran şu anda kullanılamıyor", body: "Lütfen görevliye başvurun." },
      expired: { title: "Süre doldu", body: "Güvenliğiniz için numaranızı yeniden tuşlayın." },
      gone: { title: "Randevu artık görünmüyor", body: "Numaranızı yeniden tuşlayın; sorun sürerse görevliye başvurun." },
      department: { title: "Bu randevu için burada ön görüşme yapılamıyor", body: "Lütfen görevliye başvurun." },
      elsewhere: { title: "Bu randevu için başka bir ekranda görüşme sürüyor", body: "Lütfen görevliye başvurun." },
      startFailed: { title: "Görüşme başlatılamadı", body: "Lütfen tekrar deneyin; sorun sürerse görevliye başvurun." },
      notFoundHint: "Çocuğunuz için geldiyseniz çocuğunuzun T.C. kimlik numarasını tuşlayın.",
      rateLimitedNow: "Şimdi yeniden deneyebilirsiniz.",
      childFound: "Bu randevu bir çocuk adına.",
      childMine: "Evet, bu randevu için geldik",
      childNotMine: "Bu randevu bizim değil",
      fix: "Numarayı düzelt",
      retry: "Tekrar dene",
      clear: "Baştan yaz",
      again: "Numarayı yeniden tuşla",
      // Signed 2026-12-23 as shipped, owner decision 166.
      masked: (a: string, b: string) => `Girdiğiniz numaranın son iki hanesi: ${a} ${b}`,
    },
    mic: {
      denied: { title: "Mikrofon izni yok", body: "Yanıtınızı yazabilirsiniz; sesli yanıt için görevliye başvurun." },
      noDevice: { title: "Mikrofon bulunamadı", body: "Yanıtınızı yazabilirsiniz; sesli yanıt için görevliye başvurun." },
      busy: { title: "Mikrofon başka bir uygulamada kullanılıyor", body: "Tekrar deneyin ya da yanıtınızı yazın." },
      consent: { title: "Sesli yanıt için onayınız yok", body: "Yanıtınızı yazarak verebilirsiniz." },
      relay: { title: "Ses tanıma şu anda çalışmıyor", body: "Tekrar deneyin ya da yanıtınızı yazın." },
      // Signed 2026-12-23, owner decision 166.
      noSpeech: { title: "Sesinizi duyamıyorum", body: "Mikrofona yakın konuşun ya da yanıtınızı yazın." },
      type: "Yazarak yanıtla",
      retry: "Tekrar dene",
    },
    /**
     * One calm screen for every failure the patient cannot fix (too many attempts, connection, server or start
     * failure, another department, open on another screen, kiosk not available, unknown). Signed 2026-12-23 as
     * drafted, owner decision 168 (en/ar/ru signed by owner decision 188).
     */
    halt: { title: "Şu anda devam edemiyoruz.", body: "Lütfen bir görevliye başvurun.", home: "Başa dön", code: (k: string) => `Kod: ${k}` },
    /** A completed pre-visit for the same appointment (owner decision 168, signed 2026-12-23). */
    completed: "Bu randevu için ön görüşmeniz tamamlandı.",
  },
  milestone: {
    questions: { title: "Sorular bitti", body: "Şimdi özetinize birlikte bakalım." },
    approved: { title: "Özetiniz onaylandı", body: "Son adım: okuyup imzalamak." },
  },
  welcome: {
    steps: "Nasıl ilerler?",
    step1: "Durumunuzu anlatın",
    step2: "Birkaç kısa soru",
    step3: "Özeti onaylayın",
  },
  red: {
    title: "Lütfen görevliye haber verin",
    body: "Bir sağlık çalışanının hemen sizinle ilgilenmesi gerekiyor. Lütfen yerinizden ayrılmayın.",
    replay: "Tekrar dinle",
  },
  // RED core (owner instruction 2026-12-12; new UI wording, needs review): staff are already on the way,
  // the patient answers a few short questions meanwhile and can stop at any time.
  /**
   * Signed 2026-12-14 (content/packs/SIGNOFF.md, revision 15, sign-off item 34; live bug 2026-12-12, doctor
   * panel 4 and 5): the booth's own "where" question for a complaint told with no site, behind
   * ONVIZIT_SITE_ASK. Option keys and their sites: content/lexicon/body_sites_tr.yaml `asks`.
   */
  siteAsk: {
    questions: {
      where: { text: "Bu şikâyetiniz vücudunuzun neresinde? Birden fazlasını seçebilirsiniz.", options: { bas_yuz: "Baş ya da yüz", agiz_bogaz: "Ağız, diş ya da boğaz", boyun: "Boyun", gogus: "Göğüs", karin: "Karın", sirt_bel: "Sırt ya da bel", kol: "Kol, omuz ya da el", bacak: "Bacak, diz ya da ayak", kasik: "Kasık", makat: "Makat bölgesi", cinsel_idrar: "Cinsel bölge ya da idrar yolu", tum_vucut: "Bütün vücut", diger: "Başka bir yer" } },
      epigastrium: { text: "Tam olarak neresi?", options: { gogus_kemigi_arkasi: "Göğüs kemiğinin arkası", karin_ust_orta: "Karnın üst ortası", karin_baska: "Karnın başka bir yeri" } },
      chest_flank: { text: "Göğsünüzün önünde mi, yan tarafınızda mı?", options: { gogus_onu: "Göğsün önünde", yan_taraf: "Yan tarafta" } },
      back: { text: "Arkanızın neresinde?", options: { sirtim: "Sırtımda", belim: "Belimde", oturak: "Oturak yerinde", makat: "Makat bölgesinde" } },
      hip: { text: "Kalçanızın neresinde?", options: { kalca_eklem: "Kalça ekleminde, yanda", oturak: "Oturak yerinde" } },
      groin: { text: "Kasığınızın neresinde?", options: { kasik_yani: "Kasık ile bacak arasında", karin_alti: "Karnın altında", cinsel: "Cinsel bölgede" } },
      lower: { text: "Alt bölgenizin neresinde? Birden fazlasını seçebilirsiniz.", options: { karin_alti: "Karnın altında", kasik: "Kasıkta", idrar_yolu: "İdrar yolunda", cinsel: "Cinsel bölgede", makat: "Makat bölgesinde", soylemek_istemiyorum: "Söylemek istemiyorum" } },
      wrist: { text: "Hangi bileğiniz?", options: { el_bilegi: "El bileğim", ayak_bilegi: "Ayak bileğim" } },
      side: { text: "Hangi tarafta?", options: { sag: "Sağda", sol: "Solda", iki_taraf: "İki tarafta da" } },
    },
    help: "Söylemesi zor bir yerse, listeden seçmeniz yeterli.",
    done: "Tamam",
    restateNoted: "Evet, {said} olduğunu not almıştım.",
    restateReturn: "Şimdi şu soruyu soruyorum:",
    restatePlain: "Anladım, teşekkürler.",
  },
  redCore: {
    banner: "Görevli geliyor, bu arada birkaç kısa soru",
    bannerSub: "Görevliyi beklemek isterseniz soruları durdurabilirsiniz.",
    stop: "Durdur, görevliyi bekle",
  },
  summary: {
    meta: "Özetiniz",
    title: "Ön görüşme özetiniz",
    told: "Anlattıklarınız",
    yourQuestions: "Doktorunuza sorularınız",
    yourQuestionsProxy: "Doktora sorularınız",
    department: "Bölüm",
    fixHint: "Yanlış bir bilgiye dokunup düzeltebilirsiniz.",
    readToMe: "Bana okuyun",
    stopReading: "Okumayı durdur",
    approveAll: "Hepsi doğru, onaylıyorum",
    sectionApproved: "Onaylandı",
    unconfirmed: "Henüz onaylanmadı",
    edit: "Düzelt",
    editLabel: (label: string) => `${label} için yeni bilgi`,
    status: {
      answered: "",
      not_asked: "Sorulmadı",
      unknown: "“Bilmiyorum” dediniz",
      skipped: "Geçtiniz",
    },
  },
  readback: {
    listen: "Dinle",
    listenStop: "Durdur",
    listenHint: "Metni size sesli okuyabiliriz.",
    listenFailed: "Ses şu anda çalınamadı. Metni okuyabilirsiniz.",
    /** Under a text read aloud with the read-along: each sentence can be tapped. */
    fromHereHint: "Bir cümleye dokunursanız oradan yeniden okunur.",
    meta: "Sesli okuma",
    metaTyped: "Okuma ve onay",
    title: "Lütfen bu metni yüksek sesle okuyun",
    titleTyped: "Lütfen bu metni okuyup kontrol edin",
    body: "Okumaya başlarken düğmeye dokunun, bitince bir kez daha dokunun.",
    start: "Okumaya başla",
    stop: "Okumayı bitirdim",
    recording: "Kaydediliyor",
    uploading: "Kaydınız gönderiliyor",
    uploaded: "Okumanız kaydedildi",
    redo: "Yeniden oku",
    micDenied: "Mikrofona ulaşılamadı. Lütfen görevliye haber verin.",
    attestTitle: "Onay",
    attestReadAloud: "Yukarıdaki metni yüksek sesle okudum.",
    attestReadTyped: "Yukarıdaki metni okudum ve doğru.",
    noVoiceBody: "Metni dikkatlice okuyun, sonra aşağıdaki kutuları işaretleyin.",
    attestContent: "Özetteki bilgiler doğrudur.",
    attestKvkk: "Aydınlatma metnini okudum ve anladım.",
    // Signed 2026-12-12 (ONVIZIT_LEAN_CONFIRM, default on; content/packs/SIGNOFF.md): the one-tap read-back confirmation and signature.
    leanAttestIntro: "İmzalayarak şunları onaylıyorum:",
    leanSign: "Onaylıyorum ve imzalıyorum",
    leanBody: "Metni dikkatlice okuyun, sonra aşağıda imzalayın.",
    signLabel: "İmzanız",
    typedSignatureHint: "Adınızı ve soyadınızı yazın.",
    typedSignature: "Klavye ile imzala",
    drawSignature: "Çizerek imzala",
    clearSignature: "İmzayı temizle",
    // Owner-approved (exact): shown under the pad when no canvas gives a readable PNG; «İmzala» stays off.
    signatureUnreadable: "İmzanız okunamadı. Lütfen tekrar deneyin veya görevliye haber verin.",
    sign: "İmzala",
    signing: "İmzalanıyor",
    signedTitle: "Özetiniz imzalandı",
    signedBody: "Özetiniz Önvizit'te güvenle saklanır.",
    hashLabel: "Belge kodu",
    continue: "Devam",
  },
  research: {
    meta: "Araştırma",
    title: "Bilimsel araştırmaya katılmak ister misiniz?",
    body: "Katılmak isteğe bağlıdır. Katılmamanız bakımınızı etkilemez.",
    detailsTitle: "Katılırsanız ne saklanır?",
    join: "Katılıyorum",
    decline: "Katılmak istemiyorum",
    withdrawalTitle: "Katılımınız için teşekkür ederiz",
    withdrawalBody: "Dilediğiniz zaman bu kodla katılımınızı geri çekebilirsiniz. Kodu not alın:",
    // Signed 2026-12-14 (content/packs/SIGNOFF.md, revision 15, sign-off item 35): the research consent wording
    // and the read-aloud passage step (passageConsent, passageConsentHint, passage.*), on the clinical owner's
    // instruction. Research still stays off until the ethics approval reference is configured
    // (ONVIZIT_RESEARCH_ENABLED + ONVIZIT_ETHICS_APPROVAL_REF); the legal questions for counsel are open.
    passageConsent: "Kısa bir metni sesli okumamı ve bu kaydın da araştırma için saklanmasını kabul ediyorum.",
    passage: {
      title: "Bu kısa metni sesli okur musunuz?",
      body: "Başla'ya dokunun ve metni kendi hızınızda okuyun. Bitince Durdur'a dokunun. İstemezseniz Atla'ya dokunun; bakımınız etkilenmez.",
      textLabel: "Okunacak metin",
      start: "Başla",
      stop: "Durdur",
      redo: "Yeniden kaydet",
      send: "Kaydı gönder",
      skip: "Atla",
      recording: "Kaydediliyor…",
      recorded: "Kayıt hazır.",
      uploading: "Gönderiliyor…",
      micDenied: "Mikrofon açılamadı. Bu adımı atlayabilirsiniz.",
      /** The fixed passage (src/lib/researchPassage.ts PASSAGE_ID), one sentence per line. Original text. */
      lines: [
        "Pazar sabahı erkenden kalktım ve pencereyi açtım.",
        "Dışarıda ılık bir rüzgâr esiyor, kuşlar ağaçlarda ötüşüyordu.",
        "Mutfakta çay demledim, fırından yeni çıkmış ekmeği peynir ve zeytinle masaya koydum.",
        "Kahvaltıdan sonra bej ceketimi giydim ve garajdan bisikleti çıkardım.",
        "Parkın yanındaki pazardan kırmızı domates, yeşil biber ve bir kilo üzüm aldım.",
        "Dönüşte yağmur başladı; şemsiyem yanımda olmadığı için biraz ıslandım.",
        "Evde sıcak bir duş aldım ve biraz müzik dinledim.",
        "Sakin ve güzel bir gündü.",
      ],
    },
  },
  done: {
    title: "Teşekkür ederiz",
    body: "Ön görüşmeniz tamamlandı. Özetinizi aşağıda okuyabilirsiniz.",
    summaryTitle: "Ön görüşme özetiniz",
    wait: "Lütfen sıranızı bekleyin.",
    visitTime: "Muayene saatiniz",
    location: "Muayene yeri",
    reset: (s: number) => `Bu ekran ${s} saniye sonra kapanacak.`,
    finish: "Kapat",
  },
  /** Readback/sign and Done (finish flow). */
  finish: {
    answersTitle: "Yanıtlarınız",
    skipped: "Atlandı",
    confirmQuestion: "Bu bilgiler doğru mu?",
    confirmYes: "Evet, doğru",
    confirmFix: "Düzeltmek istiyorum",
    allReviewed: "Tüm yanıtlar gözden geçirildi.",
    signedButton: "İmzalandı",
    confirmed: "Teşekkürler. Şimdi kutuları işaretleyip imzalayabilirsiniz.",
    fixTitle: "Birlikte düzeltelim",
    fixBody: "Özetinizi onayladığınız için artık buradan değiştiremiyoruz.",
    /** The read-back's "Düzeltmek istiyorum" card: where a correction goes now (no staff call). Signed (owner decision 162, 2026-12-23). */
    fixDoctor: "Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz.",
    fixBack: "Vazgeçtim, bilgiler doğru",
    signHint: "Adınızı kutuya imzalayın.",
    undo: "Geri al",
    legal: "İmzanız, özeti okuyup onayladığınızı gösterir ve özetle birlikte güvenle saklanır.",
    doneEyebrow: "Her şey tamam",
    doneLead: (department: string) => `${department} ön görüşmeniz tamamlandı. Özetinizi aşağıda okuyabilirsiniz.`,
    nextTitle: "Sıradaki adım",
  },
  /**
   * Owner decisions 98, 99, 103-105 (2026-12-20): the booth's replies to what is not an answer, said by Vela.
   * Signed by the clinician role (owner decision 105; content/phrases/SIGNOFF.md, same ids). Side
   * replies guide to the doctor (the queue: to the staff) and never answer; the Turkish texts are
   * `onvizit_protocols.dialogue.LINES_TR` (the pod's model varies them only within that intent).
   */
  dialogue: {
    side_reply_1: "Çok yerinde bir soru; bunu doktorunuz size en doğru şekilde anlatacak, ben notunu aldım.",
    side_reply_2: "Bu sorunuzun en doğru cevabını doktorunuz verecek; ben not ettim.",
    side_reply_3: "Sorunuzu anlıyorum, doktorunuz bunu sizinle konuşacak; ben not ettim.",
    side_reply_wait: "Sıranızla ilgili bilgiyi görevli arkadaşlarımız verecek; ben sorunuzu not aldım.",
    side_return: "Şimdi sorumuza dönelim.",
    off_topic_redirect: "Sizi dinlemek güzel; şimdi sağlığınızla ilgili sorularımıza dönelim.",
    restate_ack: "Evet, bunu not aldım; şimdi biraz daha ayrıntı soruyorum.",
    why: {
      safety: "Bu soruyu, gözden kaçmaması gereken önemli bir durumu atlamamak için soruyoruz.",
      details: "Şikâyetinizin ayrıntıları, doktorunuzun durumunuzu daha iyi anlamasına yardım eder.",
      history: "Geçmiş sağlık bilgileriniz, doktorunuzun size doğru ve güvenli bakabilmesi için önemlidir.",
      medicines: "Kullandığınız ilaçları bilmek, doktorunuzun size güvenle bakabilmesi için önemlidir.",
    },
  },
  /**
   * Booth design v2: "what happens next" lines (each [muted, strong, muted], so the strong words are
   * marked in the dictionary, never guessed), in-place button states.
   */
  booth2: {
    nextTitle: "Sırada ne olacak?",
    nextSummary: [
      ["Onayladıktan sonra metni ", "okuyup imzalayacaksınız", "."],
      ["Özetiniz ", "Önvizit'te güvenle saklanır", ", başka bir sisteme gönderilmez."],
      ["Yanlış bir şey görürseniz ", "satırına dokunup düzeltebilirsiniz", "."],
    ],
    saving: "Kaydediliyor…",
    ready: "Hazırız",
    /** The one check card: a read-back the patient was not sure of (`needs_check`). */
    /** Narrative facts, checked together in one card (one confirmations call). */
    factsIntro: "Anlattıklarınızı şöyle not aldım, lütfen kontrol edin.",
    factsAgain: "Listeyi güncelledim. Bir kez daha bakar mısınız?",
    factsHint: "Yanlış bir satır varsa yanındaki “Düzelt”e dokunun. Hepsi doğruysa “Evet, hepsi doğru” demeniz yeterli.",
    factsAllYes: "Evet, hepsi doğru",
    factsSave: "Tamam, böyle kaydet",
    factsUndo: "Geri al",
    factsRemoved: "Çıkarıldı",
    factsList: "Not aldıklarım",
    /**
     * Guide replies: fixed app text plus signed question fields only (never model text, never advice).
     * `intents` are whole short replies read locally when the api sends no `intent`.
     */
    /** The opening: long answers are welcome; after a narrative turn, what was noted and "anything else?". */
    helpers: "Diğer seçenekler",
    narrativeCue: "Dilediğiniz kadar anlatabilirsiniz.",
    narrativeMore: "Başka eklemek istediğiniz bir şey var mı?",
    narrativeMoreYes: "Evet, anlatayım",
    narrativeMoreNo: "Bu kadar, başka yok",
    narrativeLeft: (n: number) => `İsterseniz ${n} kez daha ekleyebilirsiniz.`,
    narrativeCovered: "Not aldıklarım",
    replyNoted: (labels: string) => `Cevabınızdan not aldım: ${labels}. Sonda birlikte kontrol edeceğiz.`,
    /** The end check read back (sim round 2, R2-M1): what an edit was read as, and words no option explains. */
    editRead: (label: string, value: string, unmatched: readonly string[], noted: boolean) =>
      `Şöyle anladım: ${label}: ${value}.` +
      (unmatched?.length ? ` “${unmatched.join("”, “")}” seçeneklerde yok; sözlerinizi not aldım.` : noted ? " Sözlerinizi de not aldım." : ""),
    editUnclear: (label: string) => `“${label}” için yazdığınızı anlayamadım. Lütfen “Düzelt”e dokunup başka sözlerle yazın.`,
    narrativeNoted: (labels: string) => `Not aldım: ${labels}.`,
    narrativeListen: "Tabii, dinliyorum.",
    guide: {
      /** Lead-in before a follow-up that carries `context.about_label` (a signed label). */
      about: (label: string) => `${label} hakkında birkaç şey daha soracağım.`,
      /** Lead-in before a question whose item the patient already told (`question.told`, sim r3 M6): a check, not a cold question. */
      told: (label: string, value: string) => `Anlattıklarınızdan not aldım: ${label}: ${value}. Önemli olduğu için bir kez daha soruyorum.`,
      why: "Haklısınız, ilgisiz görünebilir. Bazı önemli soruları herkese soruyoruz, böylece gözden bir şey kaçmasın. Kısaca cevaplarsanız hemen devam ederiz.",
      explain: (label: string, help: string | null) => `Şunu soruyorum: ${label}.${help ? ` ${help}` : ""}`,
      unclear: (label: string) => `Sizi tam anlayamadım. ${label} hakkında soruyorum; aşağıdan seçebilir ya da kendi sözlerinizle yazabilirsiniz.`,
      unclearPlain: "Sizi tam anlayamadım. Aşağıdan seçebilir ya da kendi sözlerinizle yazabilirsiniz.",
      onsetContext: "Şikâyetinizin başlangıcı hakkında:",
      acks: ["Anladım.", "Teşekkürler."],
      intents: {
        why: ["neden soruyorsunuz", "neden soruyorsun", "niye soruyorsunuz", "ne alakası var", "ne alaka", "bunun ne ilgisi var"],
        notUnderstood: ["ne demek", "ne demek bu", "ne demek istiyorsunuz", "anlamadım", "nasıl yani"],
        repeat: ["tekrar", "tekrar eder misiniz", "bir daha söyler misiniz", "tekrar söyle"],
        stop: ["yoruldum", "bitir", "bitirelim", "durmak istiyorum"],
      },
    },
  },
  /**
   * Medicine, allergy and condition lists (medicine capture): each name the booth read is a chip; an unsure
   * one asks "Bunu doğru mu duydum?", a nameless one asks the patient to type it. Fixed copy only.
   * Signed with its tr/en/ar/ru translations: content/packs/SIGNOFF.md, revision 7.
   */
  /**
   * A name given as the yes/no answer ("metoklioprit" → "Metoklopramid mi?"). Not yet signed: needs
   * native-speaker review (CHANGELOG).
   */
  listReply: {
    one: (name: string) => `${name} ${particleTr(name)}?`,
    many: "Bunları mı demek istediniz?",
    yes: "Evet, bu",
    yesMany: "Evet, bunlar",
    fix: "Hayır, düzelteyim",
    ownWords: "Yazdığınız gibi",
    carried: (done: string) => `Bunu not aldım. Başka eklemek istediğiniz varsa yazabilirsiniz; yoksa “${done}” deyin.`,
  },
  meds: {
    checkIntro: "Şunları not aldım. Lütfen bir bakın.",
    voicePrompt: "Bazı isimleri tam duyamadım. Yazabilir misiniz?",
    heard: "Bunu doğru mu duydum?",
    yes: "Evet",
    fix: "Düzelt",
    typeName: "Adını yazabilir misiniz? Kutunun üstünde yazar.",
    typeCondition: "Adını yazabilir misiniz?",
    dontKnow: "Bilmiyorum",
    save: "Kaydet",
    done: "Tamam, devam",
    suggestions: "Bunlardan biri mi?",
    /** Revision 14 (content/packs/SIGNOFF.md, clinician): a vague condition ("kalp", "tiroit") asks which one, with the signed names and "Bilmiyorum". */
    whichCondition: "Hangisi? Bilmiyorsanız da olur.",
    medicineName: "İlacın adı",
    conditionName: "Hastalığın adı",
    nameUnknown: "Adı bilinmiyor",
    confirmed: "Onaylandı",
    list: "Söyledikleriniz",
    numberCheck: (value: string) => `Bunu doğru mu duydum: ${value}?`,
    numberType: "Lütfen yazarak girin.",
    units: { mg: "mg", mcg: "mcg", g: "g", ml: "ml", unit: "ünite", tablet: "tablet", capsule: "kapsül", drop: "damla", puff: "puf" },
    perDay: (n: string) => `günde ${n}`,
    perWeek: (n: string) => `haftada ${n}`,
    perMonth: (n: string) => `ayda ${n}`,
    daily: "her gün",
    weekly: "her hafta",
    monthly: "her ay",
    when: { morning: "sabah", noon: "öğle", evening: "akşam", bedtime: "yatarken" },
    food: { fasting: "aç karnına", with_food: "tok karnına", before_meal: "yemekten önce", after_meal: "yemekten sonra" },
    asNeeded: "gerektiğinde",
    everyOtherDay: "gün aşırı",
  },
  /**
   * Medicine clarification (ONVIZIT_MED_CLARIFY): a name the lexicon does not hit exactly is offered as lexicon
   * names to pick ("Bunu mu kastettiniz?") and checked with "Ne için kullanıyorsunuz?"; a few short questions
   * follow when it is still unknown. Fixed copy only; the names are the lexicon's. See content/packs/SIGNOFF.md,
   * "Medicine clarification — revision 11".
   */
  medClarify: {
    confirmOne: "Bunu mu kastettiniz?",
    pickOne: "Bunlardan biri mi?",
    noneOfThese: "Hiçbiri",
    dontKnow: "Bilmiyorum",
    typeInstead: "Adını yazayım",
    next: "Tamam",
    dosePlaceholder: "Örneğin 50 mg",
    usedFor: "Ne için",
    prescribedBy: "Yazan",
    questions: {
      indication: "Bu ilacı ne için kullanıyorsunuz?",
      prescriber: "Bu ilacı hangi doktor ya da bölüm yazdı?",
      times: "Günde kaç kez alıyorsunuz?",
      timing: "Ne zaman alıyorsunuz? Yemekten önce mi, sonra mı?",
      dose: "Kutunun üstünde miligram gibi bir doz yazıyorsa yazabilirsiniz.",
      appearance: "İlaç neye benziyor? Şeklini ve rengini seçebilirsiniz.",
      duration: "Bu ilacı ne zamandır kullanıyorsunuz?",
    },
    rows: { when: "Ne zaman", food: "Yemekle", shape: "Şekli", colour: "Rengi" },
    indication: {
      blood_pressure: "Tansiyon",
      diabetes: "Şeker",
      heart: "Kalp",
      cholesterol: "Kolesterol",
      stomach: "Mide",
      pain: "Ağrı",
      thyroid: "Tiroit",
      blood_thinner: "Kan sulandırıcı",
      breathing: "Nefes, astım",
      mood_sleep: "Sinir, uyku",
      other: "Başka bir şey",
    },
    prescriber: {
      family: "Aile hekimi",
      internal: "Dahiliye",
      cardiology: "Kardiyoloji",
      endocrinology: "Endokrinoloji",
      psychiatry: "Psikiyatri",
      neurology: "Nöroloji",
      chest: "Göğüs hastalıkları",
      other: "Başka bir bölüm",
    },
    times: { "1": "Günde 1", "2": "Günde 2", "3": "Günde 3", "4": "Günde 4 ya da daha fazla", as_needed: "Sadece gerektiğinde" },
    shape: { round: "Yuvarlak tablet", oval: "Oval tablet", capsule: "Kapsül", liquid: "Şurup", injection: "İğne", inhaler: "Sprey, fıs fıs", other: "Başka" },
    colour: { white: "Beyaz", yellow: "Sarı", pink: "Pembe", red: "Kırmızı", blue: "Mavi", other: "Başka renk" },
    duration: { under_month: "1 aydan az", months: "Birkaç aydır", years: "1–5 yıldır", many_years: "5 yıldan fazla" },
  },
  /**
   * The stage view (the call with the host, owner decision 71), with the motivation lines and the finish
   * rows. Signed 2026-12-19, product owner (product wording; owner decision 80, which signs every Turkish
   * line drafted by then; the finish rows and the research invitation are the owner's own wording). The host's lines
   * (intro, hand-over, return) are settings, and every clinical question comes from the server; none of
   * them is here.
   */
  stage: {
    host: "Viva",
    brand: "Vivax",
    call: "Viva ile ön görüşme",
    summaryOpen: (name: string, n: number, total: number) => `Görüşme özetini aç. ${name}, ${n}/${total}`,
    historyOpen: "Görüşme geçmişini aç",
    listening: "Dinliyorum",
    waiting: "Not alıyorum",
    muted: "Mikrofon kapalı",
    micOff: "Mikrofonu kapat",
    /** RB-57: the "report a problem" control (`reports.enabled`). Signed 2026-12-21 by the owner in tr/en/ar/ru (owner decision 121).
     * Only these signed lines are shown; #328's newer labels wait on the owner's sign-off list (2026-12-24). */
    report: {
      open: "Bu satırla ilgili sorun bildir",
      title: "Bir sorun mu var?",
      body: "Az önce söylenenle ilgili ne oldu? Görüşme sürüyor; bildiriminiz yalnızca düzeltmek için kullanılır.",
      pronunciation: "Yanlış telaffuz",
      question: "Soru yanlış ya da kafa karıştırıcı",
      media: "Ses ya da görüntü sorunu",
      other: "Başka bir şey",
      noteLabel: "Kısa bir not (isteğe bağlı)",
      send: "Gönder",
      cancel: "Vazgeç",
      thanks: "Teşekkürler, ilettik.",
      failed: "Şu an iletilemedi; sorun değil, devam edebilirsiniz.",
    },
    micOn: "Mikrofonu aç",
    micDenied: "Mikrofona ulaşamadım. Yanıtınızı yazabilirsiniz.",
    /** Hearing (`hearing.prompts`): the voice meter and distance hint. Signed 2026-12-23, clinician role, owner decision 162 (docs/review/signoff-162-hearing.md). */
    hearing: {
      meter: "Ses düzeyi",
      far: "Biraz yaklaşın",
      close: "Biraz uzaklaşın",
      qualityGood: "Ses kalitesi iyi",
      qualityPoor: "Ses kalitesi düşük",
    },
    finished: "Bitirdim",
    send: "Gönder",
    typeAnswer: "Yazarak yanıtla",
    speakAnswer: "Sesle yanıtla",
    field: "Yanıtınız",
    fieldHint: "Yanıtınızı yazın",
    next: "Devam",
    ready: "Hazırım",
    noted: "Not alındı",
    corrected: "Düzeltildi",
    heard: "Söyledikleriniz",
    /** RB-67 "what we heard": the transcript in the field before it is sent. Signed (owner decision 127, 2026-12-21). */
    heardCheck: "Söylediklerinizi böyle anladık. Doğruysa gönderin, değilse düzeltin.",
    heardSend: "Böyle gönderin",
    heardAgain: "Yeniden söyleyin",
    /** Owner request 2026-12-24: the held words show with this key; only it opens the field. */
    heardEdit: "Düzenle",
    /** Owner request 2026-12-24: why the microphone shows its «!» mark (stage/hearing.ts poorReason). */
    micReason: { poorClose: "Ses çok yüksek geliyor; biraz uzaklaşın.", poorFar: "Ses çok kısık geliyor; biraz yaklaşın.", poorNoisy: "Ortam çok gürültülü; sesiniz net duyulmadı." },
    sectionDone: (name: string) => `${name} tamam`,
    close: "Kapat",
    skipped: "Boş bırakıldı",
    thinking: "Notlarıma bakıyorum…",
    thinkingLong: "Biraz uzun sürdü, kusura bakmayın. Hâlâ buradayım.",
    headStart: "Kimliğiniz ve randevunuz tamam",
    // Signed: owner decision 149 (2026-12-22). The pod keeps the voice as recorded (owner decision 96), so the
    // invitation no longer says the identity is hidden; it says the recording is not linked to it.
    researchInvite: "Ses kaydınız, kimliğinizle ilişkilendirilmeden, bu görüşmelerin sonraki hastalar için daha iyi hâle gelmesine yardımcı olur. Katılmak tamamen sizin tercihiniz; katılmasanız da muayeneniz aynı şekilde sürer.",
    summary: {
      title: "Görüşme özeti",
      left: (min: number) => (min <= 1 ? "Az kaldı, yaklaşık 1 dakika." : `Yaklaşık ${min} dakika kaldı.`),
      allDone: "Hepsi tamam.",
      upNext: (labels: string) => `Sırada: ${labels}`,
      changed: "değiştirildi",
      tired: "Yoruldum, burada bitirelim",
    },
    history: {
      title: "Görüşme geçmişi",
      hint: "Bir yanıta dokunun; soruyu yeniden açıp düzeltiriz.",
      empty: "Anlattıklarınız burada görünecek.",
      asked: (name: string, question: string) => `${name} · ${question}`,
    },
    keyboard: { label: "Ekran klavyesi", shift: "Büyük harf", backspace: "Sil", space: "Boşluk" },
    story: {
      title: "Anlattıklarınız",
      intro: "Anlattıklarınızı size okuyorum. Yanlış bir şey varsa o cümlede Düzelt'e dokunun.",
      preparing: "Anlattıklarınızı derliyorum…",
      listen: "Yeniden dinle",
      fix: "Düzelt",
      fixTitle: "Bu cümlenin doğrusunu yazın",
      save: "Kaydet",
      cancel: "Vazgeç",
      approve: "Evet, doğru",
      notApprove: "Onaylamadan bitir",
      changed: "Düzelttiğiniz hâliyle yeniden hazırladım. Lütfen bir kez daha bakın.",
      unreadable: "Bunu anlayamadım. Başka sözcüklerle yazar mısınız?",
      failed: "Bir sorun oldu. Lütfen bir kez daha deneyin.",
    },
    onboarding: {
      /** The welcome lockup under the orb logo (owner decision 156; the line of decision 45). */
      welcome: "Merhaba, hoş geldiniz! Ben Viva.",
      ask: "Merhaba. Başlamak için T.C. kimlik numaranızı tuşlayın.",
      tc: "T.C. kimlik numarası",
      tcProgress: (n: number) => `${n}/11 hane girildi`,
      erase: "Sil",
      go: "Devam",
      pick: "Bugün birden fazla randevunuz var. Hangisi için geldiniz?",
      found: "Randevunuz bulundu.",
      mine: "Evet, benim randevum",
      notMine: "Benim değil",
      today: "bugün",
      sex: { F: "Kadın", M: "Erkek" },
      age: (n: number) => `${n} yaş`,
      looking: "Randevunuza bakıyorum",
      notFound: "Randevunuzu bulamadım. Lütfen danışmaya başvurun.",
      invalid: "Numarada bir hata var gibi. Bir kez daha tuşlar mısınız?",
      busy: "Çok fazla deneme oldu. Lütfen biraz sonra yeniden deneyin.",
      starting: "Görüşmeyi hazırlıyorum",
      expired: "Biraz zaman geçti. Güvenliğiniz için numaranızı yeniden tuşlar mısınız?",
      gone: "Bu randevuyu bulamadım. Numaranızı yeniden tuşlar mısınız?",
      unavailable: "Bu bölüm için burada ön görüşme yapılamıyor. Lütfen danışmaya başvurun.",
      elsewhere: "Bu randevu için başka bir kabinde görüşme sürüyor. Lütfen danışmaya başvurun.",
      failed: "Görüşmeyi başlatamadım. Lütfen bir kez daha deneyin.",
      exists: "Bu randevu için ön görüşmeyi daha önce doldurdunuz. Baştan yapmak ister misiniz?",
      restart: "Baştan başla",
      keep: "Vazgeç",
      /** Site N6 (Signed (owner decision 162, 2026-12-23). Shown while BoothApp.LANGUAGE_FALLBACK_LINE_SIGNED): the chosen
       *  language is not installed or offered on this server and the visit goes on in Turkish. */
      languageFallback: "Seçtiğiniz dil bu cihazda şu anda kullanılamıyor. Görüşmeye Türkçe devam ediyoruz.",
      /** One pre-visit per appointment: a completed one for this appointment. Signed by the owner (decision 168, 2026-12-23). */
      completed: "Bu randevu için ön görüşmeniz tamamlandı.",
      /** The only action there (no staff call). Signed by the owner (decision 168, 2026-12-23). */
      startOver: "Başa dön",
      /** The completed pre-visit's two choices: finish, or redo (a new interview replaces the old). Owner's words (rules of 24 Dec 2026). */
      doneOk: "Tamam",
      redo: "Yeniden doldur",
    },
    done: {
      title: "Tamamlandı",
      sent: "Anlattıklarınız doktorunuza iletildi.",
      wait: "Doktorunuz sizi çağırana kadar bekleme salonunda bekleyebilirsiniz.",
      research: "Ses kaydınızla araştırmaya katkıda bulunduğunuz için teşekkür ederiz.",
      finish: "Bitir",
    },
  },
  /** Staff-only: idle lock of the staff screen, RED hand-over. */
  staff: {
    idleTitle: "Görevli ekranı kilitlenecek",
    idleBody: (s: number) => `İşlem yapılmazsa ${s} saniye içinde görevli girişine dönülecek.`,
    idleStay: "Devam ediyorum",
    idleLock: "Şimdi kilitle",
    redAck: "Görevli onayı",
    redCopy: "Görevli için (Türkçe)",
    // RED handoff (staff-only; signed revision 7, 2026-12-11, R2-C2; D1-D9, D11).
    handoffTitle: "Görevli için: hastanın anlattıkları",
    handoffUnverified: "Hikâyedeki bilgiler hasta tarafından doğrulanmadı.",
    handoffTrigger: "Acil uyarı",
    handoffComplaint: "Şikâyet",
    handoffMedicines: "İlaçlar",
    handoffAgeSex: "Yaş / cinsiyet",
    handoffAlert: "Hikâyede söylenen acil belirti",
    handoffTold: "Hastanın anlattıkları (doğrulanmadı)",
    handoffConflicts: "Çelişki",
    // The patient's stated fear ("bu tümör mü?"), kept out of the complaint (sim review r3 m4).
    handoffConcerns: "Hastanın endişesi",
    // Structured medicine / allergy / condition lists, as the patient confirmed, corrected or typed them.
    // Signed: content/packs/SIGNOFF.md, revision 7.
    handoffLists: "İlaç, alerji ve hastalık listesi",
    // RED core (owner instruction 2026-12-12; new staff wording, needs review): the core answers the patient
    // gave while staff were on the way, and how that ended.
    handoffCore: "Görevli beklenirken alınan temel bilgiler",
    handoffCoreAsking: "Hasta şu anda temel soruları yanıtlıyor.",
    handoffCoreEnded: {
      done: "Temel sorular tamamlandı.",
      patient_stop: "Hasta soruları durdurdu.",
      staff_arrived: "Görevli devraldı.",
      time_limit: "Süre doldu.",
    },
  },
} as const;

/** Top-level groups only staff reads; they are never translated. */
export const STAFF_KEYS = ["signin", "identity", "welcome", "staff"] as const;
export type StaffKey = (typeof STAFF_KEYS)[number];

/** Shape every patient-language dictionary must have: the Turkish keys, any string values. */
export type Dict = Widen<Omit<typeof tr, StaffKey>>;
