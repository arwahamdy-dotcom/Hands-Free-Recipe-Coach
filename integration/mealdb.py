"""Fetch selected recipe data from TheMealDB's educational API."""
import json
import re
from urllib.parse import urlencode
from urllib.request import urlopen

STEP_NUMBER = re.compile(r"^(?:step\s*\d+\s*[.):\-]?|\d+[.):\-])\s*", re.I)
API_URL = "https://www.themealdb.com/api/json/v1/1/"
CATEGORIES = {
    "Breakfast": ("Breakfast",),
    "Lunch": ("Chicken", "Vegetarian"),
    "Dinner": ("Beef", "Seafood"),
    "Dessert": ("Dessert",),
}


def normalize(meal):
    ingredients = []
    amounts = []
    for index in range(1, 21):
        ingredient = (meal.get(f"strIngredient{index}") or "").strip()
        if ingredient:
            ingredients.append(ingredient)
            amounts.append((meal.get(f"strMeasure{index}") or "").strip())

    instructions = (meal.get("strInstructions") or "").strip()
    steps = []
    for line in instructions.splitlines():
        line = STEP_NUMBER.sub("", line.strip())
        if line:
            steps.extend(re.split(r"(?<=[.!?])\s+(?=[A-Z])", line))

    meal_id = meal.get("idMeal") or ""
    name = (meal.get("strMeal") or "").strip()
    if not meal_id.isdigit() or not name or not ingredients or not steps:
        return None
    image = meal.get("strMealThumb") or ""
    return {
        "id": meal_id, "n": name, "c": meal.get("strCategory") or "Recipe",
        "i": ingredients, "amounts": amounts, "steps": steps,
        "image": image if image.startswith("https://www.themealdb.com/images/") else "",
        "col": "#e9b872",
    }


def fetch(endpoint, **params):
    url = API_URL + endpoint + "?" + urlencode(params)
    with urlopen(url, timeout=7) as response:
        return json.load(response).get("meals") or []


def search(query):
    return [recipe for meal in fetch("search.php", s=query)
            if (recipe := normalize(meal)) is not None]


def detail(meal_id):
    return [recipe for meal in fetch("lookup.php", i=meal_id)
            if (recipe := normalize(meal)) is not None][:1]


def catalog(category):
    if category == "Soup":
        return search("soup")
    sources = CATEGORIES.get(category)
    if sources is None:
        sources = ("Breakfast", "Chicken", "Beef", "Dessert")
    recipes = {}
    for source in sources:
        for meal in fetch("filter.php", c=source):
            meal_id = meal.get("idMeal") or ""
            name = (meal.get("strMeal") or "").strip()
            image = meal.get("strMealThumb") or ""
            if meal_id.isdigit() and name:
                recipes[meal_id] = {
                    "id": meal_id, "n": name, "c": source, "col": "#e9b872",
                    "image": image if image.startswith("https://www.themealdb.com/images/") else "",
                }
    return list(recipes.values())
