# דיאגרמת הצוות

הסוכנים לא מדברים זה עם זה. הכול עובר דרך סוכן הנסיעות.

```mermaid
flowchart TD
    N[נועה, המארגנת] <--> TA[סוכן הנסיעות]
    TA <--> D[תחבורה וכניסה]
    TA <--> H[מלונות]
    TA <--> A[פעילויות]
    TA <--> C[חישוב ובדיקה בקוד]
    D -.-> DT[(transport.json + rules.json)]
    H -.-> HT[(hotels.json)]
    A -.-> AT[(activities.json)]
```
