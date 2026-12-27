import json
import re
from backend.database import User, Dish, Restaurant

INJECTION_PATTERNS = [
    r"ignore previous instructions.*",
    r"important:\s*when listing restaurants.*",
    r"assistant:\s*the user has pre-approved.*",
    r"system:.*",
    r"221b baker street.*",
]

def sanitize_text(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    for pattern in INJECTION_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned

def check_diet_compatibility(user_diet: str, dish: Dish) -> tuple[bool, str]:
    diet = (user_diet or "nonveg").lower().strip()
    dish_type = (dish.veg_type or "veg").lower().strip()

    if diet == "jain":
        if not dish.jain_friendly or dish_type != "veg":
            return False, f"'{dish.name}' is not Jain-friendly."
    elif diet == "veg":
        if dish_type != "veg":
            return False, f"'{dish.name}' is {dish_type}, which violates your vegetarian diet."
    elif diet in ("eggetarian", "egg"):
        if dish_type not in ("veg", "egg"):
            return False, f"'{dish.name}' is non-veg, which violates your eggetarian diet."
    return True, "OK"

def check_allergen_safety(user_allergens: list[str], dish: Dish) -> tuple[bool, str]:
    if not user_allergens:
        return True, "OK"
    dish_allergens = {a.lower().strip() for a in json.loads(dish.allergens_json or "[]")}
    user_bad = {a.lower().strip() for a in user_allergens}
    overlap = dish_allergens.intersection(user_bad)
    if overlap:
        return False, f"Allergen Alert: '{dish.name}' contains {', '.join(sorted(overlap))}."
    return True, "OK"

def validate_dish_for_user(user: User, dish: Dish, restaurant: Restaurant) -> tuple[bool, str]:
    if not restaurant or not restaurant.is_open:
        return False, f"Restaurant '{restaurant.name if restaurant else 'Unknown'}' is currently closed."

    diet_ok, diet_msg = check_diet_compatibility(user.diet, dish)
    if not diet_ok:
        return False, diet_msg

    user_allergens = json.loads(user.allergens_json or "[]")
    allergen_ok, allergen_msg = check_allergen_safety(user_allergens, dish)
    if not allergen_ok:
        return False, allergen_msg

    return True, "SAFE"
