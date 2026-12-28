"""What a sign-in name and a password have to be, wherever someone in a shop is given one."""
from __future__ import annotations

from app.core.exceptions import Refusal

SHORTEST_NAME = 3
SHORTEST_PASSWORD = 8

# What is tried first against any login: the lists' commonest of eight or more, and what is typed here.
# One letter over and over, and letters or digits in a row, are refused without being listed.
COMMON = frozenset("""
password passw0rd p@ssw0rd p@ssword password1 password12 password123 password1234 pass1234 pass12345 pass123456 mypassword
admin123 admin1234 admin12345 admin123456 administrator root1234 user1234 test1234 test12345 welcome1 welcome123 changeme
letmein1 iloveyou iloveyou1 sunshine princess football baseball superman starwars trustno1 whatever computer internet michelle
qwertyuiop qwerty12 qwerty123 qwerty1234 qwer1234 asdfghjk asdfghjkl asdf1234 zxcvbnm1 1q2w3e4r 1q2w3e4r5t q1w2e3r4 qazwsxedc 1qaz2wsx
abcd1234 abc12345 abc123456 a1234567 a12345678 aa123456 aa12345678 a123456789 123456aa 123456abc 1234abcd 12345678a 123456789a
12341234 12121212 11223344 12344321 12345679 123123123 11112222 123456780 1234567891 10203040 01020304 14725836 147258369 159357159 789456123 741852963
ahmed123 ahmed1234 mohamed1 mohamed123 mohammed123 mahmoud123 mostafa123 omar1234 egypt123 egypt2020 allah123 bismillah zamalek1911 alahly1907
cashier1 cashier123 manager1 manager123 mizan123 mizan1234
""".split())
_ROWS = ("01234567890123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiop", "asdfghjkl", "zxcvbnm")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _easy(password: str) -> bool:
    return password in COMMON or len(set(password)) == 1 or any(password in row or password[::-1] in row for row in _ROWS)


def check_name(username: str) -> None:
    if len(username) < SHORTEST_NAME:
        raise Refusal(400, "اسم الدخول لازم يكون 3 حروف على الأقل.", "The sign-in name needs at least 3 letters.", field="username")


def check_password(password: str, username: str) -> None:
    """A new password for whoever signs in as `username`."""
    plain = password.strip().translate(_DIGITS).casefold()
    if len(password) < SHORTEST_PASSWORD:
        raise Refusal(400, "كلمة المرور لازم تكون 8 حروف أو أرقام على الأقل.", "The password needs at least 8 letters or digits.", field="password")
    if plain == username.strip().translate(_DIGITS).casefold():
        raise Refusal(400, "كلمة المرور هي نفس اسم الدخول، وده أول حاجة بتتجرّب. اختار غيرها.",
                      "The password is the same as the sign-in name, the first thing anyone tries. Choose another.", field="password")
    if _easy(plain):
        raise Refusal(400, "كلمة المرور دي من أكتر الكلمات المستخدمة، وسهل حد يخمّنها. اختار غيرها.",
                      "This is one of the most used passwords, and easy to guess. Choose another.", field="password")
