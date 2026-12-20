# RB-46 previous-visit context questions: new Turkish lines for clinician sign-off

Status: DRAFT, pending clinician sign-off (owner decision 80 signed only the lines that existed on 2026-12-19; these are new clinical wording). Not loaded for patients until approved: a staging or production install asks no context question until the signed file is in place.
Source: packages/protocols/tests/fixtures/context_questions_tr.draft.yaml (version context-questions-draft-1). Placeholders: {name} = medicine name as written in the hospital record; {span} = the record's words as written; {said} = the patient's own words. Counts are characters of the line as written, placeholders included.

## Questions the colleague (Vida) asks

1. `medicine_still_used` (39 chars): {name} kullanmaya devam ediyor musunuz?
2. `followup_on_mention` (68 chars): Daha önce {span} not edilmiş. Bununla ilgili bir değişiklik oldu mu?
3. `past_condition_relation` (60 chars): Daha önce {span} not edilmiş. Bu durum hâlâ devam ediyor mu?
4. `relation` (103 chars): Bunun bugünkü şikâyetinizle bir ilgisi olduğunu düşünüyor musunuz? Kendi sözlerinizle anlatabilirsiniz.
5. `open_medicines` (53 chars): Daha önce kullandığınız ilaçlarda değişiklik oldu mu?
6. `open_conditions` (57 chars): Daha önceki sağlık sorunlarınızda bir değişiklik oldu mu?

## Answer to "why are you asking me this?"

7. `why` (136 chars): Bu bilgi hastanedeki kaydınızda geçiyor. Güncel olup olmadığını doktorunuza iletmek için soruyoruz. İsterseniz bu soruyu geçebilirsiniz.

## Record lines (doctor's note and patient story; fixed, never model-worded)

8. `doctor.medicine.still_used` (60 chars): Önceki kayıttaki {name}: kullanmaya devam ettiğini belirtti.
9. `doctor.medicine.stopped` (55 chars): Önceki kayıttaki {name}: artık kullanmadığını belirtti.
10. `doctor.medicine.changed` (53 chars): Önceki kayıttaki {name} için hastanın sözü: “{said}”.
11. `doctor.medicine.unknown` (58 chars): Önceki kayıttaki {name}: kullanıp kullanmadığını bilmiyor.
12. `doctor.condition.ongoing` (49 chars): Önceki kayıttaki {name}: devam ettiğini belirtti.
13. `doctor.condition.resolved` (51 chars): Önceki kayıttaki {name}: artık olmadığını belirtti.
14. `doctor.condition.unknown` (56 chars): Önceki kayıttaki {name}: devam edip etmediğini bilmiyor.
15. `doctor.condition.said` (53 chars): Önceki kayıttaki {name} için hastanın sözü: “{said}”.
16. `doctor.mention.change_reported` (54 chars): Önceki kayıttaki {name}: değişiklik olduğunu belirtti.
17. `doctor.mention.no_change` (56 chars): Önceki kayıttaki {name}: değişiklik olmadığını belirtti.
18. `doctor.mention.unknown` (61 chars): Önceki kayıttaki {name}: değişiklik olup olmadığını bilmiyor.
19. `doctor.mention.said` (53 chars): Önceki kayıttaki {name} için hastanın sözü: “{said}”.
20. `doctor.relation.said` (82 chars): Önceki kayıttaki {name} ile bugünkü şikâyetin ilgisi için hastanın sözü: “{said}”.
21. `doctor.open_medicines.change_reported` (48 chars): Önceki ilaçlarında değişiklik olduğunu belirtti.
22. `doctor.open_medicines.no_change` (50 chars): Önceki ilaçlarında değişiklik olmadığını belirtti.
23. `doctor.open_medicines.unknown` (55 chars): Önceki ilaçlarında değişiklik olup olmadığını bilmiyor.
24. `doctor.open_medicines.said` (45 chars): Önceki ilaçları için hastanın sözü: “{said}”.
25. `doctor.open_conditions.change_reported` (56 chars): Önceki sağlık sorunlarında değişiklik olduğunu belirtti.
26. `doctor.open_conditions.no_change` (58 chars): Önceki sağlık sorunlarında değişiklik olmadığını belirtti.
27. `doctor.open_conditions.unknown` (63 chars): Önceki sağlık sorunlarında değişiklik olup olmadığını bilmiyor.
28. `doctor.open_conditions.said` (53 chars): Önceki sağlık sorunları için hastanın sözü: “{said}”.
29. `patient.medicine.still_used` (52 chars): Kaydımdaki {name} ilacını kullanmaya devam ediyorum.
30. `patient.medicine.stopped` (46 chars): Kaydımdaki {name} ilacını artık kullanmıyorum.
31. `patient.medicine.changed` (53 chars): Kaydımdaki {name} ilacı için şunu söyledim: “{said}”.
32. `patient.medicine.unknown` (61 chars): Kaydımdaki {name} ilacını kullanıp kullanmadığımı bilmiyorum.
33. `patient.condition.ongoing` (31 chars): Kaydımdaki {name} devam ediyor.
34. `patient.condition.resolved` (28 chars): Kaydımdaki {name} artık yok.
35. `patient.condition.unknown` (46 chars): Kaydımdaki {name} devam ediyor mu, bilmiyorum.
36. `patient.condition.said` (47 chars): Kaydımdaki {name} için şunu söyledim: “{said}”.
37. `patient.mention.change_reported` (45 chars): Kaydımdaki {name} ile ilgili değişiklik oldu.
38. `patient.mention.no_change` (47 chars): Kaydımdaki {name} ile ilgili değişiklik olmadı.
39. `patient.mention.unknown` (60 chars): Kaydımdaki {name} ile ilgili değişiklik oldu mu, bilmiyorum.
40. `patient.mention.said` (47 chars): Kaydımdaki {name} için şunu söyledim: “{said}”.
41. `patient.relation.said` (78 chars): Kaydımdaki {name} ile bugünkü şikâyetimin ilgisi için şunu söyledim: “{said}”.
42. `patient.open_medicines.change_reported` (48 chars): Daha önce kullandığım ilaçlarda değişiklik oldu.
43. `patient.open_medicines.no_change` (50 chars): Daha önce kullandığım ilaçlarda değişiklik olmadı.
44. `patient.open_medicines.unknown` (63 chars): Daha önce kullandığım ilaçlarda değişiklik oldu mu, bilmiyorum.
45. `patient.open_medicines.said` (59 chars): Daha önce kullandığım ilaçlar için şunu söyledim: “{said}”.
46. `patient.open_conditions.change_reported` (48 chars): Daha önceki sağlık sorunlarımda değişiklik oldu.
47. `patient.open_conditions.no_change` (50 chars): Daha önceki sağlık sorunlarımda değişiklik olmadı.
48. `patient.open_conditions.unknown` (63 chars): Daha önceki sağlık sorunlarımda değişiklik oldu mu, bilmiyorum.
49. `patient.open_conditions.said` (59 chars): Daha önceki sağlık sorunlarım için şunu söyledim: “{said}”.

## Word list a model-worded question may use besides the frame words and its span (not spoken on its own)

şu, an, anda, hâlâ, halen, sürüyor, sürüyor mu, var, mı, mi, mu, mü, ile, için, sonra, sonrasında, nasıl, peki

Total: 49 lines, 2766 characters.
