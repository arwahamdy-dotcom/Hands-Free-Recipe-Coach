"""Egyptian and Arabic recipes with paired English and Arabic cooking steps."""

# Entries contain the name, meal category, ingredients, and matching step pairs.
RECIPES = [
    ("Ful Medames", "Breakfast", ["Cooked fava beans", "Lemon", "Cumin", "Olive oil", "Salt"], [
        ("Warm the cooked fava beans with a splash of water.", "سخّني الفول المدمس مع شوية مية."),
        ("Mash some of the beans with a fork.", "اهرسي جزء من الفول بالشوكة."),
        ("Add lemon juice, cumin, salt and olive oil. Serve warm.", "ضيفي عصير الليمون والكمون والملح وزيت الزيتون، وقدّميه دافي.")]),
    ("Egyptian Taameya", "Breakfast", ["Split fava beans", "Parsley", "Coriander", "Spring onion", "Sesame", "Oil"], [
        ("Soak dried split fava beans overnight, then drain well.", "انقعي الفول المدشوش ليلة كاملة وبعدها صفّيه كويس."),
        ("Blend the beans with parsley, coriander and spring onion to form a thick paste.", "افرمي الفول مع البقدونس والكزبرة والبصل الأخضر لحد ما يبقى عجينة سميكة."),
        ("Shape small patties, dip them in sesame and fry until browned and cooked through.", "شكّلي أقراص صغيرة، غطّسيها في السمسم واقليها لحد ما تتحمّر وتستوي من جوّه.")]),
    ("Shakshuka", "Breakfast", ["Eggs", "Tomato", "Pepper", "Onion", "Cumin", "Oil"], [
        ("Soften chopped onion and pepper in a little oil.", "شوّحي البصل والفلفل المقطّع في شوية زيت."),
        ("Add chopped tomatoes and cumin, then simmer until thick.", "ضيفي الطماطم المقطعة والكمون وسيبي الصلصة تتسبّك."),
        ("Make wells, crack an egg into each and cover until the eggs are set.", "اعملي فراغات في الصلصة واكسري بيضة في كل فراغ وغطّي لحد ما البيض يستوي.")]),
    ("Za’atar Manakish", "Breakfast", ["Flatbread dough", "Za’atar", "Olive oil"], [
        ("Divide the dough into small balls and roll each one flat.", "قسّمي العجينة لكور صغيرة وافردي كل واحدة."),
        ("Mix za’atar with olive oil and spread it over the dough.", "اخلطي الزعتر بزيت الزيتون وافرديه على العجينة."),
        ("Bake in a hot oven until the edges turn golden.", "اخبزي المناقيش في فرن سخن لحد ما الأطراف تتحمّر.")]),
    ("Egyptian Koshari", "Lunch", ["Rice", "Brown lentils", "Pasta", "Cooked chickpeas", "Onion", "Tomato sauce", "Oil"], [
        ("Cook the rice, lentils and pasta separately until tender.", "اسلقي العدس والمكرونة واطبخي الرز، كل واحد لوحده."),
        ("Fry sliced onions until crisp and heat the tomato sauce.", "حمّري شرائح البصل لحد ما تبقى مقرمشة وسخّني صلصة الطماطم."),
        ("Layer the rice, lentils, pasta and chickpeas. Top with sauce and fried onions.", "رصّي الرز والعدس والمكرونة والحمص، وحطّي الصلصة والبصل المحمّر فوق.")]),
    ("Egyptian Molokhia", "Lunch", ["Chopped molokhia", "Stock", "Garlic", "Ground coriander", "Ghee"], [
        ("Heat the stock and stir in the chopped molokhia on low heat.", "سخّني الشوربة وقلّبي فيها الملوخية المفرومة على نار هادية."),
        ("Fry crushed garlic and ground coriander in ghee until fragrant.", "شوّحي الثوم المهروس والكزبرة الناشفة في السمنة لحد ما تطلع الريحة."),
        ("Stir the garlic mixture into the molokhia and serve warm.", "ضيفي طشة الثوم للملوخية وقلّبي وقدّميها دافية.")]),
    ("Mahshi Peppers", "Lunch", ["Peppers", "Rice", "Tomato", "Onion", "Parsley", "Dill", "Stock"], [
        ("Remove the pepper tops and seeds.", "شيلي رؤوس الفلفل والبذور."),
        ("Mix rinsed rice with chopped tomato, onion, parsley and dill.", "اخلطي الرز المغسول مع الطماطم والبصل والبقدونس والشبت المفرومين."),
        ("Fill the peppers loosely, add stock to the pot and simmer covered until the rice is tender.", "احشي الفلفل من غير ما تكبسي الرز، وضيفي الشوربة وغطّي الحلة لحد ما الرز يستوي.")]),
    ("Palestinian Musakhan", "Lunch", ["Chicken", "Onion", "Sumac", "Olive oil", "Flatbread"], [
        ("Cook sliced onions in olive oil until soft, then stir in sumac.", "شوّحي البصل في زيت الزيتون لحد ما يطرى، وبعدها ضيفي السماق."),
        ("Roast the chicken until the thickest part reaches 74°C.", "اشوي الفراخ لحد ما حرارة أسمك جزء توصل لـ٧٤ درجة مئوية."),
        ("Spread the onions on flatbread, add the chicken and serve warm.", "افردي البصل على الخبز، وحطّي الفراخ فوقه وقدّميه دافي.")]),
    ("Egyptian Kofta", "Dinner", ["Ground beef", "Onion", "Parsley", "Salt", "Pepper"], [
        ("Mix ground beef with grated onion, chopped parsley, salt and pepper.", "اخلطي اللحمة المفرومة مع البصل المبشور والبقدونس والملح والفلفل."),
        ("Shape the mixture into short logs and place on a baking tray.", "شكّلي الخليط صوابع كفتة ورصّيها في صينية."),
        ("Grill or bake, turning once, until the centres reach 71°C.", "اشوي الكفتة أو دخّليها الفرن وقلّبيها مرة لحد ما حرارة النص توصل لـ٧١ درجة مئوية.")]),
    ("Egyptian Chicken Fatta", "Dinner", ["Cooked chicken", "Rice", "Flatbread", "Stock", "Garlic", "Vinegar", "Tomato sauce"], [
        ("Toast pieces of flatbread and cook the rice.", "حمّصي قطع العيش واطبخي الرز."),
        ("Sauté garlic, add vinegar and tomato sauce, and simmer briefly.", "شوّحي الثوم وضيفي الخل وصلصة الطماطم وسيبيهم يغلوا شوية."),
        ("Layer bread, a little hot stock, rice and cooked chicken. Spoon the sauce over the top.", "رصّي العيش ورشّي عليه شوية شوربة سخنة، وبعدها الرز والفراخ المستوية وحطّي الصلصة فوق.")]),
    ("Chicken Shawarma", "Dinner", ["Chicken", "Yogurt", "Lemon", "Garlic", "Shawarma spices", "Flatbread"], [
        ("Coat sliced chicken with yogurt, lemon, garlic and spices.", "تبّلي شرائح الفراخ بالزبادي والليمون والثوم وبهارات الشاورما."),
        ("Cook the chicken in batches in a hot pan until it reaches 74°C.", "سوّي الفراخ على دفعات في طاسة سخنة لحد ما حرارتها توصل لـ٧٤ درجة مئوية."),
        ("Serve the chicken in warm flatbread.", "قدّمي الشاورما في عيش دافي.")]),
    ("Sayadieh", "Dinner", ["Fish fillets", "Rice", "Onion", "Fish stock", "Cumin", "Oil"], [
        ("Brown sliced onion in oil, then add rice, cumin and stock.", "حمّري البصل الشرائح في الزيت، وبعدها ضيفي الرز والكمون والشوربة."),
        ("Cover and simmer until the rice is tender.", "غطّي الحلة وسيبي الرز على نار هادية لحد ما يستوي."),
        ("Cook the fish until it reaches 63°C, then serve it over the rice.", "سوّي السمك لحد ما حرارته توصل لـ٦٣ درجة مئوية، وقدّميه فوق الرز.")]),
    ("Egyptian Red Lentil Soup", "Soup", ["Red lentils", "Water", "Onion", "Cumin", "Carrot", "Salt", "Oil", "Lemon"], [
        ("Rinse the lentils and chop the onion and carrot.", "اغسلي العدس وقطّعي البصل والجزر."),
        ("Soften the vegetables in oil. Add lentils and water and simmer until tender.", "شوّحي الخضار في الزيت، وضيفي العدس والمية وسيبيه لحد ما يستوي."),
        ("Blend until smooth, season with cumin and salt and finish with lemon.", "اضربي الشوربة لحد ما تنعم، وتبّليها بالكمون والملح واعصري الليمون في الآخر.")]),
    ("Egyptian Basbousa", "Dessert", ["Semolina", "Yogurt", "Sugar", "Ghee", "Baking powder", "Sugar syrup"], [
        ("Mix semolina, sugar and baking powder. Fold in yogurt and melted ghee.", "اخلطي السميد والسكر والبيكنج بودر، وقلّبي معاهم الزبادي والسمنة السايحة."),
        ("Spread in a greased tray and bake until golden.", "افردي الخليط في صينية مدهونة واخبزيه لحد ما يبقى دهبي."),
        ("Pour the syrup over the warm basbousa and leave it to absorb before slicing.", "اسقي البسبوسة وهي دافية بالشربات وسيبيها تتشرّبه قبل التقطيع.")]),
]


CAMERA_INGREDIENTS = {
    "Ful Medames": ["Lemon"],
    "Shakshuka": ["Eggs", "Tomato", "Pepper", "Onion"],
    "Mahshi Peppers": ["Peppers", "Tomato", "Onion", "Parsley"],
    "Egyptian Red Lentil Soup": ["Red lentils", "Onion", "Carrot", "Lemon"],
}


# Editable starting estimates for timed steps in the bundled recipes.
TIMER_MINUTES = {
    "Ful Medames": {0: 5},
    "Shakshuka": {0: 5, 1: 12, 2: 6},
    "Za’atar Manakish": {2: 10},
    "Egyptian Molokhia": {0: 5, 1: 2},
    "Mahshi Peppers": {2: 25},
    "Palestinian Musakhan": {0: 15},
    "Egyptian Chicken Fatta": {1: 5},
    "Sayadieh": {1: 18},
    "Egyptian Red Lentil Soup": {1: 25},
}


def build_recipes():
    for index, (name, category, ingredients, pairs) in enumerate(RECIPES, start=1):
        english, arabic = map(list, zip(*pairs))
        yield {"id": str(index), "n": name, "c": category, "i": ingredients,
               "steps": english, "stepsAr": arabic, "col": "#e9b872",
               "timerMinutes": TIMER_MINUTES.get(name, {}),
               **({"cameraIngredients": CAMERA_INGREDIENTS[name]} if name in CAMERA_INGREDIENTS else {})}


CATALOG = list(build_recipes())
ALIASES = ["فول", "طعمية فلافل", "شكشوكة", "مناقيش", "كشري", "ملوخية", "محشي",
           "مسخن", "كفتة", "فتة", "شاورما", "صيادية", "شوربة عدس", "بسبوسة"]


def catalog(category):
    return [recipe for recipe in CATALOG if category in ("All", recipe["c"])]


def search(query):
    query = query.casefold()
    return [recipe for recipe, alias in zip(CATALOG, ALIASES)
            if query in recipe["n"].casefold() or query in alias]


def detail(recipe_id):
    return [recipe for recipe in CATALOG if recipe["id"] == recipe_id]
