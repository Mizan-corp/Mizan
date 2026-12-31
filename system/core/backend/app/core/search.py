"""Finding a person or a company by what somebody types, one rule for customers and suppliers. Here, because either can be on without the other."""

# Written either way: «أحمد» and «احمد», «مكتبة» and «مكتبه», and the digits of an Arabic keyboard.
EITHER = ("أإآىة٠١٢٣٤٥٦٧٨٩", "ااايه0123456789")
_MARKS = "+-./()"


def named_or_numbered(search: str | None, table: str, params: dict) -> str:
    """The condition that finds a customer or a supplier (`table`: its alias) by what somebody typed: every word of it somewhere
    in the name, or the number. Empty when nothing was typed."""
    one_way, other = EITHER
    words = (search or "").lower().translate(str.maketrans(one_way, other)).split()
    if not words:
        return ""
    params |= {f"word{i}": w for i, w in enumerate(words)}
    named = " AND ".join(f"strpos(translate(lower({table}.name), '{one_way}', '{other}'), :word{i}) > 0" for i in range(len(words)))
    # A number without its spaces and marks, and past ten digits without the country's code.
    params["number"] = "".join(words).translate(str.maketrans("", "", _MARKS))
    if params["number"].isdecimal():
        params["number"] = params["number"][-10:]
    return f"(({named}) OR (:number <> '' AND strpos(translate(lower({table}.phone), '{one_way} {_MARKS}', '{other}'), :number) > 0))"
