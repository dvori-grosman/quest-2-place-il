# איך מריצים
1. יוצרים בשורש הריפו קובץ `.env` לפי `.env.example`, עם מפתח אחד לפחות: OpenRouter או Gemini. המודל נקבע ב-`OPENROUTER_MODELS`.
2. מריצים מהשורש (Python 3.9 ומעלה, בלי התקנות): `python your_solution/yourProjectCode/run_all.py`
3. הפקודה בודקת כל סוכן לבד, מריצה את הצוות על s1 עד s4, שומרת תוצרים ומפעילה את הבודק. להרצה חלקית מוסיפים שמות, למשל `run_all.py s2 s4` או `run_all.py hotels`.
4. הסוכן היחיד משלב 1: `pip install -r your_solution/yourProjectCode/requirements.txt`, ואז `python your_solution/yourProjectCode/agent.py s2`.
