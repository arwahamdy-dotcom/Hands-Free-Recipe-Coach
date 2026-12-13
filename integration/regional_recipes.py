"""TheMealDB catalog and on-demand translation of cooking instructions."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from html import unescape
import json
import re
from urllib.parse import urlencode
from urllib.request import urlopen

import arabic_recipes as local

API = "https://www.themealdb.com/api/json/v1/1/"
AREAS = ("Egyptian", "Moroccan", "Tunisian", "Algerian")
WORLD_CATEGORIES = {
    "Breakfast": ("Breakfast",),
    "Lunch": ("Chicken", "Vegetarian"),
    "Dinner": ("Beef", "Seafood"),
    "Dessert": ("Dessert",),
    "All": ("Breakfast", "Chicken", "Vegetarian", "Beef", "Seafood", "Dessert"),
}
BREAKFAST = re.compile(r"ful medames|feteer|shakshuka|chakchouka|menemen|eggs?|amlou|flatbread|berber bread|briks?", re.I)
DESSERT = re.compile(r"biscuits?|ghoriba|pudding|konafa|kunafa|baklava|makrout|makroud|cake|basbousa", re.I)
ARABIC_SEARCH = {"كشري": "koshari", "ملوخية": "mulukhiyah", "فول": "ful medames", "فطير": "feteer",
                 "شاورما": "shawarma", "فتة": "fatteh", "شكشوكة": "shakshuka", "كسكسي": "couscous",
                 "كفتة": "kefta", "طاجن": "tagine"}


def get_json(url, **params):
    with urlopen(url + "?" + urlencode(params), timeout=6) as response:
        return json.load(response)


def area_recipes(area):
    meals = get_json(API + "filter.php", a=area).get("meals") or []
    recipes = []
    for meal in meals:
        name = meal["strMeal"].strip()
        if DESSERT.search(name):
            categories = ("Dessert",)
        elif re.search(r"soup|chorba|harira", name, re.I):
            categories = ("Soup",)
        elif BREAKFAST.search(name):
            categories = ("Breakfast",)
        else:
            categories = ("Lunch", "Dinner")
        image = meal.get("strMealThumb") or ""
        recipes.append({"id": meal["idMeal"], "n": name, "c": area, "categories": categories,
                        "image": image if image.startswith("https://www.themealdb.com/images/") else "",
                        "col": "#e9b872"})
    return recipes


@lru_cache(maxsize=1)
def online_catalog():
    with ThreadPoolExecutor(max_workers=len(AREAS)) as pool:
        return [recipe for group in pool.map(area_recipes, AREAS) for recipe in group]


def meal_card(meal, category="Recipe"):
    image = meal.get("strMealThumb") or ""
    return {"id": meal["idMeal"], "n": meal["strMeal"].strip(),
            "c": meal.get("strArea") or meal.get("strCategory") or category,
            "image": image if image.startswith("https://www.themealdb.com/images/") else "",
            "col": "#e9b872"}


def world_category(category):
    return [meal_card(meal, category)
            for meal in (get_json(API + "filter.php", c=category).get("meals") or [])]


def unique_recipes(recipes):
    unique = {}
    for recipe in recipes:
        unique.setdefault(recipe["id"], recipe)
    return list(unique.values())


@lru_cache(maxsize=6)
def world_catalog(category):
    if category == "Soup":
        return [meal_card(meal) for meal in (get_json(API + "search.php", s="soup").get("meals") or [])]
    sources = WORLD_CATEGORIES.get(category, ())
    if not sources:
        return []
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        recipes = [recipe for group in pool.map(world_category, sources) for recipe in group]
    if category == "All":
        try:
            previous_selection = get_json(API + "search.php", f="b").get("meals") or []
            recipes.extend(meal_card(meal) for meal in previous_selection)
        except (OSError, ValueError):
            pass
    return recipes


def catalog(category):
    try:
        regional = [recipe for recipe in online_catalog()
                    if category == "All" or category in recipe["categories"]]
    except (OSError, ValueError):
        regional = []
    try:
        international = world_catalog(category)
    except (OSError, ValueError):
        international = []
    built_in = local.catalog(category)
    if not regional and not international:
        built_in = [{**recipe, "fallback": True} for recipe in built_in]
    return unique_recipes(regional + international + built_in)


def search(query):
    name = ARABIC_SEARCH.get(query, query.casefold())
    try:
        regional = [recipe for recipe in online_catalog() if name in recipe["n"].casefold()]
    except (OSError, ValueError):
        regional = []
    try:
        international = [meal_card(meal) for meal in (get_json(API + "search.php", s=name).get("meals") or [])]
    except (OSError, ValueError):
        international = []
    return unique_recipes(regional + international) or [
        {**recipe, "fallback": True} for recipe in local.search(query)]


@lru_cache(maxsize=128)
def detail(recipe_id):
    if int(recipe_id) < 100:
        return local.detail(recipe_id)
    meals = get_json(API + "lookup.php", i=recipe_id).get("meals") or []
    if not meals:
        return []
    meal = meals[0]
    summary = meal_card(meal)
    ingredients, amounts = [], []
    for index in range(1, 21):
        ingredient = (meal.get(f"strIngredient{index}") or "").strip()
        if ingredient:
            ingredients.append(ingredient)
            amounts.append((meal.get(f"strMeasure{index}") or "").strip())
    instructions = (meal.get("strInstructions") or "").strip()
    # Keep source wording and order. Split numbered paragraphs and sentence boundaries.
    instructions = re.sub(r"(?i)(?:^|\n|\s)(?:step\s+\d+[.:]?|\d+\.(?=\s+[A-Z]))\s+", "\n", instructions)
    steps = [line.strip() for line in re.split(r"\r?\n+|(?<=[.!?])\s+(?=[A-Z])", instructions) if line.strip()]
    if not steps or not ingredients:
        return []
    return [{**summary, "i": ingredients, "amounts": amounts, "steps": steps}]


@lru_cache(maxsize=256)
def translate_step(recipe_id, index):
    recipes = detail(recipe_id)
    if not recipes or not 0 <= index < len(recipes[0]["steps"]):
        raise ValueError("Unknown recipe step")
    recipe = recipes[0]
    if "stepsAr" in recipe:
        return recipe["stepsAr"][index]
    text = recipe["steps"][index]
    chunks = []
    while len(text.encode()) > 450:
        split = text.rfind(" ", 0, 360)
        split = split if split > 0 else 350
        while len(text[:split].encode()) > 450:
            split -= 1
        chunks.append(text[:split])
        text = text[split:].lstrip()
    chunks.append(text)
    result = []
    for chunk in chunks:
        payload = get_json("https://api.mymemory.translated.net/get", q=chunk, langpair="en|ar")
        translation = (payload.get("responseData") or {}).get("translatedText", "")
        if str(payload.get("responseStatus")) != "200" or not re.search(r"[\u0600-\u06ff]", translation):
            raise ValueError("Arabic translation unavailable")
        result.append(unescape(translation))
    return " ".join(result)
