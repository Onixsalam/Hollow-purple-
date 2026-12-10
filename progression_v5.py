"""INFINITE WORLD V5 progression catalog."""
TALENTS = {
 "جادوگر": ("VOID SPARK", "Rare", "در نبرد تمرینی، آسیب جادویی پایه +۳."),
 "جنگجو": ("IRON HEART", "Rare", "در نبرد تمرینی، آسیب پایه +۳."),
 "کماندار": ("EAGLE SIGHT", "Rare", "در نبرد تمرینی، آسیب پایه +۳."),
 "قاتل": ("SHADOW TRACE", "Rare", "در نبرد تمرینی، آسیب پایه +۳."),
}
AWAKENING_REQUIREMENTS = {"level": 10, "gold": 100, "awakening_core": 3}
def can_awaken(level, gold, cores):
 return level >= 10 and gold >= 100 and cores >= 3
