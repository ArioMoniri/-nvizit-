# Pack wording review, December 2026

**Status: signed (SIGNOFF.md revision 5, `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction).** The patient-facing Turkish wording was rewritten to sound like a
kind, experienced triage nurse (short spoken Turkish, `siz` form, B1). Item ids, option codes, rules and every
number are unchanged; only text changed. The packs below are listed as *pending* in
[content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md) until the clinical owner signs the new hashes.
Production refuses to start with pending packs; staging and dev start and log a warning.

How to sign: read every row, then move the pack hashes from the *Pending re-signoff* table to the
*Signed pack hashes* table in SIGNOFF.md and add a revision row (same PR).

Item labels and section titles are not changed. RED scripts keep their fixed opening
"Lütfen hemen görevliye haber verin".

| Pack | Line | Old | New |
| --- | --- | --- | --- |
| `common.yaml` | 23 | Bugün hastaneye hangi şikâyetle geldiniz? Kısaca yazın veya söyleyin. | Sizi bugün buraya ne getirdi? Kendi sözlerinizle kısaca anlatabilirsiniz. |
| `common.yaml` | 24 | Sizi en çok rahatsız eden şeyi kendi sözlerinizle anlatın. | Sizi en çok ne rahatsız ediyorsa onunla başlayın, acele etmeyin. |
| `common.yaml` | 32 | Bu şikâyet ne zaman başladı? | Peki, bu şikâyet ne zaman başladı? |
| `common.yaml` | 37 | Birkaç ay veya daha önce | Birkaç ay önce ya da daha da önce |
| `common.yaml` | 43 | Şikâyetiniz şu anda ne kadar şiddetli? 0 hiç yok, 10 dayanılmaz demektir. | Şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek. |
| `common.yaml` | 71 | Şu anda hamile olma olasılığınız var mı? | Şu anda hamile olma ihtimaliniz var mı? |
| `common.yaml` | 72 | Bu bilgi, size yapılacak tetkiklerin güvenli seçilmesi için sorulur. | Bunu, yapılacak tetkiklerin sizin için güvenli olması için soruyoruz. |
| `common.yaml` | 78 | Herhangi bir ilaca, yiyeceğe veya başka bir şeye alerjiniz var mı? | Herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjiniz var mı? |
| `common.yaml` | 85 | Neye alerjiniz var? Lütfen yazın veya söyleyin. | Neye alerjiniz var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. |
| `common.yaml` | 93 | Düzenli olarak kullandığınız bir ilaç var mı? | Her gün ya da düzenli kullandığınız bir ilaç var mı? |
| `common.yaml` | 100 | Hangi ilaçları kullanıyorsunuz? Hatırladıklarınızı yazın veya söyleyin. | Hangi ilaçları kullanıyorsunuz? Hatırladığınız kadarını söylemeniz yeterli. |
| `common.yaml` | 101 | İlaç kutusu yanınızdaysa adını oradan okuyabilirsiniz. | Kutusu yanınızdaysa, ilacın adını üzerinden okuyabilirsiniz. |
| `common.yaml` | 151 | Lütfen hemen görevliye haber verin. Size hemen yardım edilecek. | Lütfen hemen görevliye haber verin. Merak etmeyin, size hemen yardım edeceğiz. |
| `common.yaml` | 15 | Alerji ayrıntısı | Alerjileriniz hakkında |
| `common.yaml` | 16 | İlaç ayrıntısı | İlaçlarınız hakkında |
| `dahiliye.yaml` | 17 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `dahiliye.yaml` | 18 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `dahiliye.yaml` | 19 | Lütfen hemen görevliye haber verin. | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. |
| `dahiliye.yaml` | 21 | Sindirim şikâyetleri | Mide ve bağırsak şikâyetleri |
| `dahiliye.yaml` | 79 | Sindirim şikâyetleri | Mide ve bağırsak şikâyetleri |
| `dahiliye.yaml` | 39 | Ateşiniz var mı veya son günlerde ateşiniz oldu mu? | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? |
| `dahiliye.yaml` | 46 | Ölçtüyseniz ateşiniz en fazla kaç derece oldu? | Ölçtüyseniz, ateşiniz en yüksek kaç dereceydi? |
| `dahiliye.yaml` | 56 | Ateşiniz kaç gündür var? | Ateşiniz kaç gündür sürüyor? |
| `dahiliye.yaml` | 73 | Karın ağrınız aniden başladı ve çok mu şiddetli? | Karın ağrınız birden başladı ve çok mu şiddetli? |
| `dahiliye.yaml` | 80 | Bunlardan hangileri sizde var? Birden fazla seçebilirsiniz. | Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz. |
| `dahiliye.yaml` | 92 | Son aylarda istemeden kilo verdiniz mi? | Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi? |
| `dahiliye.yaml` | 98 | Son zamanlarda kendinizi her zamankinden daha yorgun hissediyor musunuz? | Son zamanlarda kendinizi her zamankinden yorgun hissediyor musunuz? |
| `dahiliye.yaml` | 104 | İdrara çıkarken yanma veya sık idrara çıkma oluyor mu? | Tuvalete çıkarken yanma oluyor mu, ya da çok sık mı tuvalete gidiyorsunuz? |
| `dahiliye.yaml` | 111 | Daha önce size söylenen durumlardan hangileri var? Birden fazla seçebilirsiniz. | Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz. |
| `dahiliye.yaml` | 149 | Lütfen hemen görevliye haber verin. Görevli size hemen yardımcı olacak. Bu sırada oturarak bekleyin. | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin. |
| `genel.yaml` | 17 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `genel.yaml` | 18 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `genel.yaml` | 19 | Lütfen hemen görevliye haber verin. | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. |
| `genel.yaml` | 36 | Ateşiniz var mı veya son günlerde ateşiniz oldu mu? | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? |
| `genel.yaml` | 43 | Bunlardan hangileri sizde var? Birden fazla seçebilirsiniz. | Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz. |
| `genel.yaml` | 29 | Bu soruyu herkese soruyoruz. Son zamanlarda kendinize zarar vermeyi veya yaşamınıza son vermeyi düşündüğünüz oldu mu? | Bu soruyu herkese soruyoruz. Son zamanlarda kendinize zarar vermeyi ya da hayatınıza son vermeyi düşündüğünüz oldu mu? |
| `genel.yaml` | 30 | Yanıtınız yalnızca sizinle ilgilenecek sağlık ekibiyle paylaşılır. İsterseniz bu soruyu görevliyle de konuşabilirsiniz. | Yanıtınızı yalnızca sizinle ilgilenecek sağlık ekibi görür. İsterseniz bunu bir görevliyle yüz yüze de konuşabilirsiniz. |
| `genel.yaml` | 55 | Doktorunuzun size daha önce söylediği uzun süreli bir sağlık sorununuz var mı? | Daha önce bir doktorun size söylediği, uzun süredir devam eden bir sağlık sorununuz var mı? |
| `gogus_hastaliklari.yaml` | 17 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `gogus_hastaliklari.yaml` | 18 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `gogus_hastaliklari.yaml` | 19 | Lütfen hemen görevliye haber verin. | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. |
| `gogus_hastaliklari.yaml` | 71 | Ateşiniz var mı veya son günlerde ateşiniz oldu mu? | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? |
| `gogus_hastaliklari.yaml` | 99 | Son aylarda istemeden kilo verdiniz mi? | Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi? |
| `gogus_hastaliklari.yaml` | 143 | Lütfen hemen görevliye haber verin. Görevli size hemen yardımcı olacak. Bu sırada oturarak bekleyin. | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin. |
| `gogus_hastaliklari.yaml` | 21 | Maruz kalınan şeyler | Ortamdaki toz ve maddeler |
| `gogus_hastaliklari.yaml` | 105 | Maruz kalınan şeyler | Ortamdaki toz ve maddeler |
| `gogus_hastaliklari.yaml` | 51 | Öksürüğünüz kaç haftadır var? | Öksürüğünüz kaç haftadır sürüyor? |
| `gogus_hastaliklari.yaml` | 61 | Öksürürken çıkan balgamınız ne renk? | Öksürünce balgam çıkıyorsa, rengi nasıl? |
| `gogus_hastaliklari.yaml` | 64 | Beyaz veya renksiz | Beyaz ya da renksiz |
| `gogus_hastaliklari.yaml` | 65 | Sarı veya yeşil | Sarı ya da yeşil |
| `gogus_hastaliklari.yaml` | 77 | Yürürken veya merdiven çıkarken nefesiniz daralıyor mu? | Yürürken ya da merdiven çıkarken nefesiniz daralıyor mu? |
| `gogus_hastaliklari.yaml` | 93 | Geceleri çok terleyip uyandığınız oluyor mu? | Geceleri ter içinde uyandığınız oluyor mu? |
| `gogus_hastaliklari.yaml` | 106 | İşinizde veya evinizde bunlardan hangilerine sık maruz kalıyorsunuz? Birden fazla seçebilirsiniz. | İşte ya da evde bunlardan hangileriyle sık sık karşılaşıyorsunuz? Birden fazlasını seçebilirsiniz. |
| `kardiyoloji.yaml` | 17 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `kardiyoloji.yaml` | 18 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `kardiyoloji.yaml` | 19 | Lütfen hemen görevliye haber verin. | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. |
| `kardiyoloji.yaml` | 117 | Daha önce size söylenen durumlardan hangileri var? Birden fazla seçebilirsiniz. | Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz. |
| `kardiyoloji.yaml` | 173 | Lütfen hemen görevliye haber verin. Görevli size hemen yardımcı olacak. Bu sırada oturarak bekleyin. | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin. |
| `kardiyoloji.yaml` | 31 | Göğsünüzde ağrı, baskı veya sıkışma hissi var mı? | Göğsünüzde ağrı, baskı ya da sıkışma gibi bir his var mı? |
| `kardiyoloji.yaml` | 39 | Göğüs ağrınız dinlenirken oldu ve 20 dakikadan uzun sürdü mü? | Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü? |
| `kardiyoloji.yaml` | 40 | Otururken veya yatarken başlayan ve geçmeyen ağrıyı düşünün. | Otururken ya da yatarken başlayıp bir türlü geçmeyen bir ağrıyı düşünün. |
| `kardiyoloji.yaml` | 48 | Göğüs ağrınızla birlikte soğuk terleme veya nefes darlığı oldu mu? | Göğüs ağrınızla birlikte soğuk ter ya da nefes darlığı oldu mu? |
| `kardiyoloji.yaml` | 55 | Son günlerde bayıldınız mı veya kısa bir süre kendinizi kaybettiniz mi? | Son günlerde bayıldığınız ya da kısa bir süre kendinizden geçtiğiniz oldu mu? |
| `kardiyoloji.yaml` | 62 | Göğüs ağrınız daha çok ne zaman oluyor? | Peki, göğüs ağrınız daha çok ne zaman geliyor? |
| `kardiyoloji.yaml` | 64 | Yürürken veya merdiven çıkarken | Yürürken ya da merdiven çıkarken |
| `kardiyoloji.yaml` | 73 | Kalbinizin çok hızlı veya düzensiz attığını hissediyor musunuz? | Kalbinizin çok hızlı ya da düzensiz attığını hissettiğiniz oluyor mu? |
| `kardiyoloji.yaml` | 79 | Yürürken veya merdiven çıkarken nefesiniz eskisinden daha çabuk daralıyor mu? | Yürürken ya da merdiven çıkarken eskisinden daha çabuk nefes nefese kalıyor musunuz? |
| `kardiyoloji.yaml` | 87 | Ağrınızı hangileri anlatıyor? Birden fazla seçebilirsiniz. | Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz. |
| `kardiyoloji.yaml` | 99 | Ağrınız başka bir yere yayılıyor mu? | Ağrı başka bir yere de vuruyor mu? |
| `kardiyoloji.yaml` | 110 | Ayak bileklerinizde veya bacaklarınızda şişlik var mı? | Ayak bileklerinizde ya da bacaklarınızda şişlik fark ettiniz mi? |
| `noroloji.yaml` | 17 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `noroloji.yaml` | 18 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `noroloji.yaml` | 19 | Lütfen hemen görevliye haber verin. | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. |
| `noroloji.yaml` | 143 | Lütfen hemen görevliye haber verin. Görevli size hemen yardımcı olacak. Bu sırada oturarak bekleyin. | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin. |
| `noroloji.yaml` | 31 | Yüzünüzde, kolunuzda veya bacağınızda tek tarafta aniden güçsüzlük ya da uyuşma oldu mu? | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? |
| `noroloji.yaml` | 38 | Aniden konuşmakta veya size söyleneni anlamakta zorlandınız mı? | Birden konuşmakta ya da size söyleneni anlamakta zorlandığınız oldu mu? |
| `noroloji.yaml` | 52 | Bu baş ağrısı aniden mi başladı ve hayatınızda yaşadığınız en şiddetli baş ağrısı mı? | Bu baş ağrısı birden başladı ve şimdiye kadar yaşadığınız en şiddetli baş ağrısı mı? |
| `noroloji.yaml` | 59 | Baş ağrınız ne sıklıkla oluyor? | Baş ağrınız ne kadar sık oluyor? |
| `noroloji.yaml` | 70 | Görmenizde yeni bir bulanıklık, çift görme veya kayıp oldu mu? | Gözlerinizde yeni başlayan bulanıklık, çift görme ya da görme kaybı oldu mu? |
| `noroloji.yaml` | 76 | Yakın zamanda kasılma nöbeti geçirdiniz mi? | Yakın zamanda kasılma nöbeti geçirdiğiniz oldu mu? |
| `noroloji.yaml` | 82 | Başınız dönüyor mu veya dengenizi kaybettiğiniz oluyor mu? | Başınız dönüyor mu, ya da dengenizi kaybettiğiniz oluyor mu? |
| `noroloji.yaml` | 90 | Baş ağrınızla ilgili hangileri doğru? Birden fazla seçebilirsiniz. | Baş ağrınız için hangileri doğru? Birden fazlasını seçebilirsiniz. |
| `noroloji.yaml` | 101 | Ellerinizde veya ayaklarınızda sık sık karıncalanma oluyor mu? | Ellerinizde ya da ayaklarınızda sık sık karıncalanma oluyor mu? |
| `noroloji.yaml` | 107 | Son zamanlarda unutkanlığınız arttı mı? | Son zamanlarda eskisinden daha çok şey unuttuğunuzu fark ettiniz mi? |
| `ortopedi.yaml` | 17 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `ortopedi.yaml` | 18 | Teşekkür ederiz. Lütfen sıranızı bekleyin. | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. |
| `ortopedi.yaml` | 19 | Lütfen hemen görevliye haber verin. | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. |
| `ortopedi.yaml` | 142 | Lütfen hemen görevliye haber verin. Görevli size hemen yardımcı olacak. Bu sırada oturarak bekleyin. | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin. |
| `ortopedi.yaml` | 31 | Ağrınız veya şikâyetiniz en çok nerede? | Peki, ağrınız ya da şikâyetiniz tam olarak nerede? |
| `ortopedi.yaml` | 46 | Şikâyetiniz bir düşme, çarpma veya kaza sonrasında mı başladı? | Bu şikâyet bir düşme, çarpma ya da kazadan sonra mı başladı? |
| `ortopedi.yaml` | 54 | Yaralanan kol veya bacağınızda soğukluk, solukluk ya da his kaybı var mı? | Yaralanan kolunuzda ya da bacağınızda soğukluk, solukluk veya his kaybı var mı? |
| `ortopedi.yaml` | 61 | Yaralanan bacağınıza basabiliyor veya kolunuzu kullanabiliyor musunuz? | Yaralanan bacağınıza basabiliyor ya da kolunuzu kullanabiliyor musunuz? |
| `ortopedi.yaml` | 69 | Bel ağrınızla birlikte idrarınızı veya dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? |
| `ortopedi.yaml` | 76 | Bacaklarınızda güçsüzlük veya uyuşma var mı? | Bacaklarınızda güçsüzlük ya da uyuşma var mı? |
| `ortopedi.yaml` | 82 | Ağrıyan yerde şişlik, kızarıklık ve sıcaklık var mı? | Ağrıyan yer şiş, kızarık ve dokununca sıcak mı? |
| `ortopedi.yaml` | 94 | Sabahları eklemlerinizde yarım saatten uzun süren bir tutukluk oluyor mu? | Sabah kalktığınızda eklemleriniz yarım saatten uzun süre tutuk mu kalıyor? |
| `ortopedi.yaml` | 101 | Hangi işleri yaparken zorlanıyorsunuz? Birden fazla seçebilirsiniz. | Günlük işlerden hangilerini yaparken zorlanıyorsunuz? Birden fazlasını seçebilirsiniz. |

## Revision 4: full department list and new questions

**Status: signed (SIGNOFF.md revision 5, `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction).** Nothing in this section is signed. Every new number (budgets,
age gates, input costs) carries the unsigned marker `TODO: requires clinical sign-off` and every pack
hash is in the *Pending re-signoff* table of SIGNOFF.md. Production refuses to start until they are
signed; staging and dev start and log a warning. The en/ar/ru texts are AI drafts like the rest.

### Departments

The booth lists every department below, by Turkish name in Turkish alphabetical order, with Genel last.
Unknown department codes still resolve to `genel`.

| Code | Name | Department-specific content |
| --- | --- | --- |
| `beyin_cerrahisi` | Beyin ve Sinir Cerrahisi | Red flags: sudden one-sided weakness or numbness; new bladder/bowel control problem with back pain |
| `pediatri` | Çocuk Sağlığı ve Hastalıkları (Pediatri) | Own child core (`common_cocuk.yaml`), asked to the companion about "çocuğunuz". Red flags: fever in a baby under three months (age gated), very sleepy or hard to wake, breathing difficulty, dehydration signs, seizure, bleeding that does not stop. Pregnancy question only from age 12 |
| `dahiliye` | Dahiliye (İç Hastalıkları) | Unchanged items; name now "Dahiliye (İç Hastalıkları)" |
| `dermatoloji` | Dermatoloji | Red flags: rash with sores or blisters in mouth, eyes or genital area; sudden swelling of face, lips or tongue |
| `dis_hekimligi` | Diş Hekimliği / Ağız ve Diş Sağlığı | Red flag: face or neck swelling with difficulty swallowing or breathing |
| `endokrinoloji` | Endokrinoloji ve Metabolizma | bölüme özgü soru eklenmedi, klinik içerik gerekli |
| `enfeksiyon_hastaliklari` | Enfeksiyon Hastalıkları | Fever question; red flags with fever: neck stiffness, non-fading purplish rash |
| `fiziksel_tip_rehabilitasyon` | Fiziksel Tıp ve Rehabilitasyon | bölüme özgü soru eklenmedi, klinik içerik gerekli |
| `gastroenteroloji` | Gastroenteroloji | Red flags: blood in vomit or stool / black stool; sudden very severe abdominal pain |
| `genel` | Genel | Generic content moved unchanged to `common_genel.yaml` (self-harm screening, fever, general complaints); `chronic_illness` and `previous_surgery` moved to `common.yaml` |
| `genel_cerrahi` | Genel Cerrahi | Red flags: very severe abdominal pain with a board-hard abdomen; vomiting blood or coffee-ground vomit |
| `gogus_hastaliklari` | Göğüs Hastalıkları | Unchanged |
| `goz_hastaliklari` | Göz Hastalıkları | Red flags: sudden loss of vision; painful red eye with change in vision; chemical in the eye |
| `hematoloji` | Hematoloji | bölüme özgü soru eklenmedi, klinik içerik gerekli |
| `kadin_dogum` | Kadın Hastalıkları ve Doğum | Obstetric history asked for women; when pregnant, red flags: vaginal bleeding, very severe abdominal pain, clearly reduced fetal movements, fluid leakage |
| `kalp_damar_cerrahisi` | Kalp ve Damar Cerrahisi | Red flags: sudden limb pain with coldness, pallor or numbness; sudden tearing chest or back pain |
| `kardiyoloji` | Kardiyoloji | Unchanged |
| `kulak_burun_bogaz` | Kulak Burun Boğaz | Red flags: difficulty breathing or stridor; cannot swallow saliva / drooling |
| `nefroloji` | Nefroloji | bölüme özgü soru eklenmedi, klinik içerik gerekli |
| `noroloji` | Nöroloji | Unchanged |
| `ortopedi` | Ortopedi ve Travmatoloji | Unchanged items; name now "Ortopedi ve Travmatoloji" |
| `plastik_cerrahi` | Plastik Rekonstrüktif ve Estetik Cerrahi | bölüme özgü soru eklenmedi, klinik içerik gerekli |
| `psikiyatri` | Psikiyatri | Self-harm screening (from `common_genel`) plus a harm-to-others red flag |
| `romatoloji` | Romatoloji | bölüme özgü soru eklenmedi, klinik içerik gerekli |
| `tibbi_onkoloji` | Tıbbi Onkoloji | Chemotherapy in the last month; if yes or unknown, red flag: fever or shivering |
| `uroloji` | Üroloji | Red flags: cannot pass urine; sudden testicular pain (asked when sex is erkek or not stated) |

Departments marked "bölüme özgü soru eklenmedi, klinik içerik gerekli" ask the common core plus the
generic content of Genel (`common_genel.yaml`). Every department RED script starts with
"Lütfen hemen görevliye haber verin".

### New common questions (`common.yaml`, every adult department)

Section order of the patient read-back: Şikâyetiniz, Ağrınız, Sağlık bilgileriniz, İlaçlarınız ve
alerjileriniz, Önemli belirtiler, Ayrıntılar.

| Item | Asked when | Text |
| --- | --- | --- |
| `onset_unit` | onset is not "Bugün" | Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi? |
| `onset_amount` | same | Yaklaşık ne kadar önce başladı? Sadece sayıyı söylemeniz yeterli. (read back as "3 gün önce") |
| `pain_present` | always (T1) | Şu anda vücudunuzun herhangi bir yerinde ağrı var mı? |
| `pain_score` | pain yes | Ağrınıza 0 ile 10 arasında kaç puan verirsiniz? 0 hiç ağrı yok, 10 ise dayanılmaz demek. |
| `pain_frequency` | pain yes | Ağrınız sürekli mi, yoksa gelip gidiyor mu? (`aralikli`, `surekli`) |
| `pain_sites` | pain yes | Ağrınız nerede? Birden fazlasını seçebilirsiniz. (baş … diğer, exam-form codes) |
| `pain_qualities` | pain yes | Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz. (künt … diğer, exam-form codes) |
| `chronic_illness`, `chronic_illness_list` | always / if yes | moved from genel; list: Bu sağlık sorunlarının adını söyleyebilir misiniz? Hatırladığınız kadarı yeterli. |
| `diabetes` | always (T1) | Size daha önce şeker hastalığı olduğu söylendi mi? |
| `hypertension` | always (T1) | Size daha önce yüksek tansiyonunuz olduğu söylendi mi? |
| `previous_surgery`, `surgery_list` | always / if yes | moved from genel (now T1); list: Hangi ameliyatları oldunuz? Hatırladığınız kadarını söylemeniz yeterli. |
| `fall_risk` | always (T2) | Bunlardan sizin için geçerli olan var mı? (walking, seeing, walking aid, fall in the last year, none) |
| `blood_group` | always (T2) | Kan grubunuzu biliyor musunuz? Biliyorsanız listeden seçebilirsiniz. (A/B/AB/0, Rh+/−, Bilmiyorum) |
| `height_cm`, `weight_kg` | always (T2) | Boyunuz / Kilonuz yaklaşık kaç …? (read back with BMI, "beyan") |
| `lmp_days_ago` | pregnancy yes, or women in kadin_dogum | Son adet kanamanız yaklaşık kaç gün önce başladı? (read back as "N hafta, N gün önce") |
| `gravida`, `parite`, `abortus`, `dc_count`, `ectopic_count`, `living_children` | same | number questions |
| `father_blood_group` | same | Bebeğin babasının kan grubunu biliyor musunuz? |

Fall-risk answers are recorded like any other answer; they do not change triage and raise no flag.

### Numbers awaiting sign-off

Budgets of the 20 new department packs (copied from Genel: 600 s, 0.6, 30 questions, 20/15/12 s),
free-text costs of `chronic_illness_list`, `surgery_list` and the child core, the child age gates
(pregnancy from 12, infant module under 1 year) and the child high-severity threshold (8).

## Pack revision 33 (2026-12-22): signed 2026-12-23 (owner decision 160)

The packs of revision 33 (owner decisions 151, 152 and 155, on-site sim items 2 and 6, on-site round 4) were signed as drafted by the owner in the clinician role on 2026-12-23 (decision 160); the signed wording is listed in docs/review/signoff-r33.md and the hashes are in the signed table of content/packs/SIGNOFF.md.

## Pack revision 38 (2026-12-23): signed 2026-12-23 (owner decision 201)

The packs of revision 38 (the reconciliation of revisions 31 and 33) were signed by the owner in the clinician role on 2026-12-23 (decision 201); the signed wording is listed in docs/review/signoff-r38.md and the hashes are in the signed table of content/packs/SIGNOFF.md.

## Pack revision 44 (2026-12-26): signed; C-MED medical gate passed 2026-12-30

Owner signed the wording, the new RED rule and the removal of `y_chest_pain_exertion` on 2026-12-26 (relayed by the
orchestrator in chat); the pack hash waits for C-MED's medical gate.

C-SIM verify-5 finding 13 (C-MED ruling (a)): `kardiyoloji` `cp_rest_20min` gains two told-check texts, used only when the story told a chest pain lasting 20 minutes or more and said no word of rest. They state only what was said and ask the rest:

- `text_told_duration_tr`: «Göğüs ağrınızın 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?»
- `text_told_duration_proxy_tr`: «Hastanın göğüs ağrısının 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?»

AI-drafted en/ar/ru lines are under `told_duration` / `told_proxy_duration` in content/packs/i18n. C-MED's ruling on the answers: «Hayır» records `cp_rest_20min` no, and «Bilmiyorum» to this check is RED by the new rule `r_cp_told_20min_onset_unknown`. It reads the new staff-only, never-asked item `cp_told_20min` («Anlatımda 20 dakikadan uzun göğüs ağrısı»), which is recorded from the story's words when the check is answered, so the told duration stays in the staff summary. The new rule and the item's label also need the owner's sign-off. The exertional question asked about there is revision 47 below. No other item, rule, option or threshold changed. The hash is under "Pending re-signoff" in content/packs/SIGNOFF.md (row 44), awaiting the owner's sign-off in the clinician role.

## Pack revision 45 (2026-12-26): signed; C-MED medical gate passed 2026-12-30

C-SIM verify-5 finding 10: in `kadin_dogum`, in a pregnancy, the signed pre-eclampsia warning signs (`obs_severe_headache_vision`, `obs_upper_abdominal_pain`, `obs_sudden_swelling`) and the signed week question (`gestation_weeks`) are asked before the severity, the allergies, the medicines and the history block (precedence rows; tiers unchanged). Ordering only: no wording, option, rule or threshold changed, and no translated text (en/ar/ru re-pinned). The hash is under "Pending re-signoff" in content/packs/SIGNOFF.md (row 45), awaiting the owner's sign-off in the clinician role.

## Pack revision 46 (2026-12-26): signed; C-MED medical gate passed 2026-12-30

Owner signed the wording on 2026-12-26 (relayed by the orchestrator in chat); the hashes wait for C-MED's medical
gate.

C-SIM verify-5 finding 12 (C-MED ruling (c)): a patient answers «Hayır» to the pregnancy question and a later reply
states a pregnancy («Hamileyim, 26 haftalığım»). The pregnancy question is put once more, at once, before the next
questions, as a check of what was said. «Evet» opens the obstetric red flags and the check of the told week;
«Bilmiyorum» opens the obstetric red flags; «Hayır» keeps «no». Once per visit: a later statement only adds to the
staff line. The staff line keeps the patient's words whatever the answer.

- `pregnancy` `text_told_restated_tr`: «Hamile olduğunuzu söylediniz. Şu anda hamile misiniz?»
- `pregnancy` `text_told_restated_proxy_tr`: «Hastanın hamile olduğunu söylediniz. Hasta şu anda hamile mi?»
- New staff-only `pregnancy_stated_later` (never asked), label «Gebeliği önce yok dedi, sonra belirtti»; its
  `text_tr` «Hamile olduğunuzu söylediniz mi?» is never shown (staff-only items need a question text).
- Triggers `t_obstetric` (common) and `t_kd_warning` (kadin_dogum) also open on «Bilmiyorum» after such a statement.

AI-drafted en/ar/ru lines are under `told_restated` / `told_proxy_restated` and `pregnancy_stated_later` in
content/packs/i18n/*/common.yaml. No RED or YELLOW rule changed; `common` changes the hash of every pack built on it (not `pediatri`).

C-MED's gate of e712bc1ff (before READY):

- Every statement keeps its words on the staff line, joined «1. kez: "…"; 2. kez: "…"»; a statement after
  RED is never asked but its words are kept.
- In a relative's session «hasta hamile» / «kızım hamile» is the patient's pregnancy; the relative's own
  «hamileyim» is not.
- New staff-only item `pregnancy_stated_outside` (never asked; Turkish label signed: owner decision 222, 2026-12-26, relayed by the orchestrator; recorded by C-FLOW; en/ar/ru pending), men only since the
  owner's ruling below: «Gebelikten söz etti; kayıtlı cinsiyeti erkek, gebelik soruları sorulmadı» — en
  "Mentioned a pregnancy; registered sex is male, pregnancy questions not asked" (ar/ru drafted). It opens nothing.
- Owner rulings of 2026-12-26: a woman's own pregnancy statement opens the obstetric red flags at any age,
  under 18 and over 60 included (a told fact, checked like the story's). A man (the appointment's sex or his
  answer «Erkek») is never asked the pregnancy question, its re-ask or any question only a pregnancy opens;
  any words of a pregnancy, anyone's («eşim hamile»), reach the staff line only.


## Pack revision 47 (2026-12-26): signed; C-MED medical gate passed 2026-12-30

The owner approved the wording exactly as drafted on 2026-12-26 (relayed by the orchestrator in chat); the pack hash
(with revision 44) waits for C-MED's medical gate. C-MED ruling (b) on finding 13: a new `kardiyoloji` T0 red flag
`cp_exertion_20min`.

- `text_tr`: «Yürürken ya da merdiven çıkarken başlayan göğüs ağrınız, durup dinlendiğiniz halde 20 dakikadan uzun sürdü mü?»
- `text_proxy_tr`: «Hastanın yürürken ya da merdiven çıkarken başlayan göğüs ağrısı, durup dinlendiği halde 20 dakikadan uzun sürdü mü?»
- `label_tr` (staff): «Eforla başlayıp dinlenmeyle 20 dakikada geçmeyen göğüs ağrısı»
- en/ar/ru texts and relative's forms as approved; the en/ar/ru labels are AI drafts (staff-facing).

«Evet» is RED (`r_cp_exertion_20min`, `s_red_cardiac`); a direct «Bilmiyorum» is the staff line «Yanıtlanmadı: …»
only. Owner question: should «Bilmiyorum» be RED? It opens only with a chest pain, when the pain comes on exertion
(or both), its trigger is «Bilmiyorum», or the told 20-minute check was answered «Hayır»; it comes before the
severity, the allergies, the medicines and the history block. Never filled from the story: a told-check wording
that states only what was said is not drafted, so it is always asked directly. Owner question: draft one?
