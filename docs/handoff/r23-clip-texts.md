# Revision 23: new Turkish spoken texts that need clips (not rendered)

Each row is a text `services/inference/scripts/verify_manifest.py` lists without a clip after revision 23 (a text that
already has a clip, the same exact words, counts 0). Character count = `len()` of the exact text.

| # | File | Field | Text | Characters |
| --- | --- | --- | --- | --- |
| 1 | ui_phrases_tr.yaml | `phrases[40].text_tr` | Son olarak ailenizle ilgili birkaç kısa soru soracağım. | 55 |
| 2 | common.yaml | `items[34].text_tr` | Kaç kız kardeşiniz var? | 23 |
| 3 | common.yaml | `items[34].text_proxy_tr` | Hastanın kaç kız kardeşi var? | 29 |
| 4 | common.yaml | `items[35].text_tr` | Kaç erkek kardeşiniz var? | 25 |
| 5 | common.yaml | `items[35].text_proxy_tr` | Hastanın kaç erkek kardeşi var? | 31 |
| 6 | common.yaml | `items[36].text_tr` | Çocuğunuz var mı? | 17 |
| 7 | common.yaml | `items[36].text_proxy_tr` | Hastanın çocuğu var mı? | 23 |
| 8 | common.yaml | `items[37].text_tr` | Kaç kız çocuğunuz var? | 22 |
| 9 | common.yaml | `items[37].text_proxy_tr` | Hastanın kaç kız çocuğu var? | 28 |
| 10 | common.yaml | `items[38].text_tr` | Kaç erkek çocuğunuz var? | 24 |
| 11 | common.yaml | `items[38].text_proxy_tr` | Hastanın kaç erkek çocuğu var? | 30 |
| 12 | common.yaml | `items[39].text_tr` | Çocuklarınızdan birinin sürekli bir sağlık sorunu var mı? | 57 |
| 13 | common.yaml | `items[39].text_proxy_tr` | Hastanın çocuklarından birinin sürekli bir sağlık sorunu var mı? | 64 |
| 14 | common.yaml | `items[39].text_variants[0].text_tr` | Çocuğunuzun sürekli bir sağlık sorunu var mı? | 45 |
| 15 | common.yaml | `items[40].text_tr` | Hangi sağlık sorunu var? Hangi çocuğunuzda olduğunu da söyleyebilirsiniz. | 73 |
| 16 | common.yaml | `items[40].text_proxy_tr` | Hangi sağlık sorunu var? Hastanın hangi çocuğunda olduğunu da söyleyebilirsiniz. | 80 |
| 17 | common.yaml | `items[41].text_proxy_tr` | Hastanın anne, baba ya da kardeşlerinde bunlardan biri var mı? Birden fazlasını seçebilirsiniz. | 95 |
| 18 | common.yaml | `items[41].text_variants[0].text_tr` | Anne ya da babanızda bunlardan biri var mı? Birden fazlasını seçebilirsiniz. | 76 |
| 19 | common.yaml | `items[41].options[3].text_tr` | İnme (felç) | 11 |
| 20 | common.yaml | `items[41].options[4].text_tr` | Kanser | 6 |
| 21 | common.yaml | `items[42].text_tr` | Hangi hastalık? Ailenizde kimde olduğunu da söyleyebilirsiniz. | 62 |
| 22 | common.yaml | `items[42].text_proxy_tr` | Hangi hastalık? Hastanın ailesinde kimde olduğunu da söyleyebilirsiniz. | 71 |
| 23 | common_cocuk.yaml | `items[22].text_tr` | Çocuğunuzun kaç kız kardeşi var? | 32 |
| 24 | common_cocuk.yaml | `items[23].text_tr` | Çocuğunuzun kaç erkek kardeşi var? | 34 |
| 25 | common_cocuk.yaml | `items[24].text_tr` | Daha önce bir doktorun çocuğunuza söylediği, uzun süredir devam eden bir sağlık sorunu var mı? | 94 |
| 26 | common_cocuk.yaml | `items[26].text_tr` | Çocuğunuz daha önce ameliyat oldu mu? | 37 |
| 27 | common_cocuk.yaml | `items[27].text_tr` | Hangi ameliyatları oldu? Hatırladığınız kadarını söylemeniz yeterli. | 68 |
| 28 | common_cocuk.yaml | `items[28].text_tr` | Çocuğunuzun anne, baba ya da kardeşlerinde bunlardan biri var mı? Birden fazlasını seçebilirsiniz. | 98 |
| 29 | common_cocuk.yaml | `items[28].options[2].text_tr` | Annesinde ya da babasında kalp krizi, stent ya da bypass | 56 |
| 30 | common_cocuk.yaml | `items[29].text_tr` | Hangi hastalık? Kimde olduğunu da söyleyebilirsiniz. | 52 |

**Total: 1,418 characters** in 30 texts (the drafts: adult H1–H8 892, paediatric P1–P3 471, O-1 55). The owner approved 1,610 (1,363 + 247 optional); only O-1 of the optional texts was approved, so 192 approved characters are unused. `verify_manifest` fails on these until they are rendered.
