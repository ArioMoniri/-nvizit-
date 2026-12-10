# Pack wording review, December 2026

**Status: awaiting clinical re-signoff.** The patient-facing Turkish wording was rewritten to sound like a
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
