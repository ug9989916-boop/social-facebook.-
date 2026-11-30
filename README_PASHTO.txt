د Facebook Clone د چلولو لارښود
===============================

۱) Python نصب کړه.
۲) دا ZIP فایل Extract کړه.
۳) د Facebook-Clone فولډر په VS Code کې خلاص کړه.
۴) Terminal خلاص کړه او دا کمانډ اجرا کړه:

    pip install -r requirements.txt

۵) سرور چالان کړه:

    uvicorn main:app --reload

۶) په Browser کې دا پته خلاصه کړه:

    http://127.0.0.1:8000

د API اسناد:
    http://127.0.0.1:8000/docs

موجود امکانات:
- Register او Login
- د متن پوسټ
- د عکس او ویډیو پورته کول (تر ۵۰MB)
- Like / Unlike
- Comment
- Share شمېرل
- خپل پوسټ حذفول د API له لارې

مهم:
- د معلوماتو فایل database.db په خپله د لومړي ځل په چالانېدو جوړېږي.
- د اپلوډ شوو فایلونو ځای static/uploads دی.
- دا د زده کړې او لومړنۍ نسخې پروژه ده، د عام استعمال او لویو کاروونکو لپاره لا امنیتي،
  د فایل ذخیره، moderation، rate limiting، backup او production configuration ته اړتیا لري.
- د انټرنېټ پر سر له خپرولو مخکې SECRET_KEY په چاپېریالي متغیر کې بدل کړه.
