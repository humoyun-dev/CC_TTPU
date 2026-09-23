"""Pochta IXTIYORIY — shaxsni Telegram tasdiqlaydi, login esa talaba ID

Revision ID: 0017
Revises: 0016
Create Date: 2026-09-23

NEGA: pochta ro'yxatdan o'tishning TO'SIG'I edi, chunki `@turin.uz` manzili
"bu odam TTPU'da" degan yagona dalil edi — talabalar reestri yo'q edi
(qaror B). Migratsiya 0016 reestrni keltirdi, ya'ni dalil boshqa joydan
keladi va pochtani majburiy qilib ushlab turishning sababi qolmadi.

Pochta O'CHIRILMAYDI — IXTIYORIY bo'ladi: talaba uni keyin profil bo'limidan
qo'shadi va u parol tiklash zaxira kanali bo'lib qoladi. Telegram yo'qolsa
zaxira kanalsiz talaba butunlay chiqib ketardi.

LOGIN = TALABA ID. Yangi ustun QO'SHILMADI: `users.username` allaqachon bor
(noyob, `String(50)`) va `classify_identifier` uni tushunadi, ya'ni
`/auth/login` kodiga ham tegilmaydi. Talaba ID normallashtirilib
(`registry_service.normalize_id` bilan bir xil qoida: faqat harf/raqam,
keyin kichik harf) shu ustunga yoziladi.

SHAXS TASDIG'I endi IKKI YO'LDAN BIRI: pochta tasdiqlangan YOKI Telegram
bog'langan. `email_verified` ustuni O'Z MA'NOSIDA qoladi (pochta
tasdiqlandimi), lekin kirish qo'riqchisi endi ikkalasini ham qabul qiladi —
aks holda pochtasiz talaba o'z hisobiga kira olmasdi.
"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


# Orqaga qaytish pochtani "tiklay" olmagani uchun o'rniga belgi yozadi
# (pastga qarang). Yuqoriga qaytganda O'SHA BELGI TOZALANADI — aks holda u
# qatorda abadiy qolib, `MeOut` (EmailStr) ni yiqitardi: `.invalid` domenida
# nuqta yo'q, ya'ni u haqiqiy pochta ham emas. Bu nazariy emas: migratsiya
# sinovi (`test_m9`) har yurishda downgrade->upgrade qiladi.
_PLACEHOLDER = "pochtasiz.%@invalid"

UPGRADE = [
    "ALTER TABLE users ALTER COLUMN corporate_email DROP NOT NULL",
    f"""UPDATE users SET corporate_email = NULL
         WHERE corporate_email LIKE '{_PLACEHOLDER}'""",
    # Mavjud talabalar ham ID bilan kira olsin. Normallashtirish SQL'da
    # takrorlanadi (`registry_service.normalize_id` bilan bir xil qoida) —
    # migratsiya ilova kodini import qilmasligi kerak, aks holda kelajakda
    # o'sha funksiya o'zgarsa eski migratsiya boshqacha ishlab ketardi.
    #
    # Nizo bo'lsa TEGILMAYDI: xodim `username` i talaba ID'siga to'g'ri kelib
    # qolsa, uni jimgina o'g'irlagandan ko'ra bo'sh qoldirgan ma'qul —
    # bunday talaba pochtasi bilan kiraveradi va xodim ko'radi.
    """UPDATE users u
          SET username = lower(regexp_replace(s.student_id_number, '[^A-Za-z0-9]', '', 'g'))
         FROM students s
        WHERE s.user_id = u.id
          AND u.username IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM users x
               WHERE x.username = lower(regexp_replace(s.student_id_number, '[^A-Za-z0-9]', '', 'g'))
          )""",
]

# ORQAGA QAYTISH POCHTANI QAYTA TIKLAY OLMAYDI. Pochtasiz yaratilgan hisobda
# manzil HECH QACHON bo'lmagan, ya'ni "tiklash" uchun ma'lumot yo'q. `NOT NULL`
# ni qaytarish uchun o'rniga ISHLAMAYDIGAN belgi yoziladi (`.invalid` — RFC
# 2606 bo'yicha hech qachon mavjud bo'lmaydigan domen, ya'ni tasodifan
# haqiqiy manzilga aylanib qolmaydi).
#
# Muqobili — downgrade'ni umuman rad etish edi; u holda migratsiya
# to'plamining orqaga/oldinga sinovi (`test_m9`) ishlamay qolardi va
# migratsiyalar umuman tekshirilmasdi.
DOWNGRADE = [
    # Belgi QAYTA TIKLANADIGAN shaklda: yuqoridagi `UPGRADE` uni aynan shu
    # naqsh bo'yicha topib NULL ga qaytaradi, ya'ni aylanma YO'QOTISHSIZ.
    """UPDATE users
          SET corporate_email = 'pochtasiz.' || id::text || '@invalid'
        WHERE corporate_email IS NULL""",
    "ALTER TABLE users ALTER COLUMN corporate_email SET NOT NULL",
]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
