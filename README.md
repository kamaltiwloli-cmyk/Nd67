# Nd67 — لقطات أسعار 1xBet قبل المباراة

- `collect.py` (NBA) و`collect_football.py` (الدوريات الخمسة) و`collect_nhl.py` (NHL).
- التشغيل: مهام GitHub Actions تُطلق من cron-job.org (workflow_dispatch)، مع جدولة احتياطية كل ساعة.
- البيانات: `data/YYYY-MM-DD/HHMM_x1_markets.csv.gz` و`data_football/YYYY-MM-DD/HHMM_x1_football.csv.gz` و`data_nhl/YYYY-MM-DD/HHMM_x1_nhl.csv.gz` — فقط الأسعار التي تغيّرت منذ اللقطة السابقة.
- الأعمدة: وقت الجلب UTC، المباراة، وقت البداية، الدقائق قبل البداية، السوق الفرعي، G/T/P (رموز السوق والجهة والخط في 1xBet)، اللاعب، السعر العشري.
- NHL: الأسواق الرئيسية + التسديدات على المرمى، دقائق العقوبات، الفوز بالمواجهات، أهداف التفوق العددي، إحصاءات اللاعبين — للمباراة كاملة ولكل شوط. يُجمع منذ 30 نوفمبر 2026.

## Market names / أسماء الأسواق
`x1_markets_en.json` maps each 1xBet group `G` to its name (`N`) and each selection `T` to its label (`T`).
Built from 1xBet's own files `https://v3.traincdn.com/genfiles/cms/betstemplates/bets_model_short_en_{0..79}.json`.
In labels, `[]` = player name, `()` = line `P`. Example: G 6953 = "Total Shots On Goal", T 5551 = "[] Over ()".
