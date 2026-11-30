# Nd67 — لقطات أسعار 1xBet قبل المباراة

- `collect.py` (NBA) و`collect_football.py` (الدوريات الخمسة).
- التشغيل: مهام GitHub Actions تُطلق من cron-job.org (workflow_dispatch)، مع جدولة احتياطية كل ساعة.
- البيانات: `data/YYYY-MM-DD/HHMM_x1_markets.csv.gz` و`data_football/YYYY-MM-DD/HHMM_x1_football.csv.gz` — فقط الأسعار التي تغيّرت منذ اللقطة السابقة.
- الأعمدة: وقت الجلب UTC، المباراة، وقت البداية، الدقائق قبل البداية، السوق الفرعي، G/T/P (رموز السوق والجهة والخط في 1xBet)، اللاعب، السعر العشري.
