# Mergy
**שלוש זוויות, טיול אחד.** הפתרון שלי ל-Quest 2 של Place-IL: תכנון טיול קבוצתי.

[![סרטון הסבר על צוות הסוכנים](your_solution/demo/quest2-explainer.gif)](your_solution/demo/quest2-explainer.mp4)

לחיצה על התמונה פותחת את הסרטון המלא.

צוות של ארבעה סוכנים שמתכנן טיול לחמישה מטיילים: סוכן נסיעות שמנהל, ושלושה מתמחים (תחבורה וכניסה, מלונות, פעילויות). קודם כל סוכן מחזיר כרטיס הצעה קצר לכל יעד, ורק אחרי שנבחר יעד מתכננים לעומק. קוד מחשב עלויות ובודק אילוצים.
נבנה ב-Python עם Tool Calling, מול OpenRouter או Gemini. התוצרים נוצרו עם Gemini 3.8 Flash דרך OpenRouter, והסוכן היחיד רץ על Gemini 3.5 Flash Lite.
מריצים: `python your_solution/yourProjectCode/run_all.py`, אחרי שיוצרים `.env` עם מפתח. [הוראות מלאות](your_solution/yourProjectCode/README.md)
