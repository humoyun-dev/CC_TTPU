"""O'zbekiston hududlari — katalog (`CatalogItemType.REGION`) uchun yagona ro'yxat.

`scripts.seed` (dev demo) va `scripts.import_legacy` (eski tizimdan ko'chirish)
ikkalasi ham shundan oladi. `seed` ni import qilib bo'lmaydi: u production'da
parol talab qilib `SystemExit` beradi. (kod, uz, ru, en)
"""

REGIONS = [
    ("TASHKENT_CITY", "Toshkent shahri", "город Ташкент", "Tashkent city"),
    ("TASHKENT", "Toshkent viloyati", "Ташкентская область", "Tashkent region"),
    ("ANDIJAN", "Andijon viloyati", "Андижанская область", "Andijan region"),
    ("BUKHARA", "Buxoro viloyati", "Бухарская область", "Bukhara region"),
    ("FERGANA", "Farg'ona viloyati", "Ферганская область", "Fergana region"),
    ("JIZZAKH", "Jizzax viloyati", "Джизакская область", "Jizzakh region"),
    ("KASHKADARYA", "Qashqadaryo viloyati", "Кашкадарьинская область", "Kashkadarya region"),
    ("KHOREZM", "Xorazm viloyati", "Хорезмская область", "Khorezm region"),
    ("NAMANGAN", "Namangan viloyati", "Наманганская область", "Namangan region"),
    ("NAVOI", "Navoiy viloyati", "Навоийская область", "Navoi region"),
    ("SAMARKAND", "Samarqand viloyati", "Самаркандская область", "Samarkand region"),
    ("SURKHANDARYA", "Surxondaryo viloyati", "Сурхандарьинская область", "Surkhandarya region"),
    ("SYRDARYA", "Sirdaryo viloyati", "Сырдарьинская область", "Syrdarya region"),
    ("KARAKALPAKSTAN", "Qoraqalpog'iston Respublikasi", "Республика Каракалпакстан",
     "Republic of Karakalpakstan"),
]
