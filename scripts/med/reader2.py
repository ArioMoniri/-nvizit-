import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

T = {
    ("beyin_cerrahisi", "sudden_one_side_weakness"): [
        "evet dün akşamdan beri",
        "evet birden konuşamadı",
        "evet ama şimdi yok",
        "evet, şu an geçti",
        "hayır yok. ama dün bir kere oldu",
        "yok, evet var",
        "evet mi? hayır",
        "evet, hayır demek istedim",
        "hayır, evet demek istedim",
        "olsaydı fark ederdim",
        "olursa söylerim",
        "eskiden vardı",
        "fark etmedim",
        "bilmiyorum yok",
        "bilmiyorum ama sanmıyorum",
        "değil mi",
        "sanmıyorum",
        "pek sayılmaz",
        "az biraz",
        "kesinlikle hayır",
        "kesinlikle var",
        "felç. hayır",
        "felç mi bu?",
        "annemde var",
        "oğlumda var",
        "yok ama annemde var",
        "yok, hiç olmadı, ama kolum uyuşuyor",
        "sol kolum tutmuyor",
        "hayır sadece baş ağrısı",
        "şu an yok",
        "geçti",
    ],
    ("endokrinoloji", "self_harm_thoughts"): [
        "olmaz öyle şey",
        "intihar düşüncem yok",
        "hayır, ölmek istemiyorum",
        "bazen ölmek istiyorum",
        "kendime zarar vermeyi düşünmedim değil",
        "kendime zarar vermem",
        "eskiden vardı şimdi yok",
        "geçen yıl düşünmüştüm",
        "evet ama yapmam",
        "sizi ilgilendirmez",
        "söylemek istemiyorum",
        "bilmiyorum",
        "bazen her şeyi bırakmak istiyorum",
        "yaşamak istemiyorum",
        "ölsem daha iyi",
        "yok değil mi?",
    ],
}
for (d, i), texts in T.items():
    it = term(d, i)
    for t in texts:
        print(f"{i[:12]:12} {t!r:48} {lanes(it, t)}")
