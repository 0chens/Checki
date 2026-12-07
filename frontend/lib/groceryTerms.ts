// Common grocery searches for the search bar's autocomplete. Matching runs in the
// browser, so suggestions are instant and never use SerpApi searches.

const TERMS_BY_CATEGORY: Record<string, string[]> = {
  Produce: [
    "bananas", "apples", "gala apples", "honeycrisp apples", "granny smith apples", "oranges",
    "navel oranges", "clementines", "lemons", "limes", "red seedless grapes", "green grapes",
    "strawberries", "blueberries", "raspberries", "blackberries", "watermelon", "cantaloupe",
    "pineapple", "mango", "peaches", "pears", "plums", "cherries", "kiwi", "avocados",
    "tomatoes", "roma tomatoes", "cherry tomatoes", "grape tomatoes", "russet potatoes",
    "red potatoes", "sweet potatoes", "yellow onions", "red onions", "green onions", "garlic",
    "ginger root", "carrots", "baby carrots", "celery", "broccoli", "cauliflower", "spinach",
    "baby spinach", "kale", "romaine lettuce", "iceberg lettuce", "spring mix salad",
    "bagged salad", "cucumbers", "zucchini", "bell peppers", "red bell peppers",
    "jalapeno peppers", "white mushrooms", "corn on the cob", "green beans", "asparagus",
    "brussels sprouts", "cabbage", "cilantro", "parsley", "fresh basil",
  ],
  "Dairy & eggs": [
    "whole milk gallon", "whole milk half gallon", "2% milk gallon", "2% milk half gallon",
    "1% milk", "skim milk", "lactose free milk", "organic whole milk", "almond milk", "oat milk",
    "soy milk", "chocolate milk", "heavy whipping cream", "half and half", "coffee creamer",
    "large eggs dozen", "cage free large eggs", "brown eggs", "liquid egg whites",
    "salted butter", "unsalted butter", "margarine", "greek yogurt", "vanilla yogurt",
    "plain yogurt", "cottage cheese", "sour cream", "cream cheese", "shredded cheddar cheese",
    "shredded mozzarella cheese", "sliced american cheese", "sliced swiss cheese",
    "parmesan cheese", "string cheese", "feta cheese", "provolone cheese", "block cheddar cheese",
  ],
  "Meat & seafood": [
    "boneless skinless chicken breast", "boneless skinless chicken thighs", "whole chicken",
    "chicken wings", "rotisserie chicken", "ground beef", "lean ground beef 93/7",
    "ground turkey", "ribeye steak", "sirloin steak", "beef stew meat", "pork chops",
    "pork tenderloin", "bacon", "thick cut bacon", "breakfast sausage", "italian sausage",
    "hot dogs", "deli sliced turkey", "deli sliced ham", "sliced salami", "pepperoni",
    "salmon fillet", "raw shrimp", "frozen cooked shrimp", "tilapia fillets", "cod fillets",
    "canned tuna", "canned salmon",
  ],
  Bakery: [
    "sliced white bread", "whole wheat bread", "multigrain bread", "sourdough bread",
    "rye bread", "hamburger buns", "hot dog buns", "bagels", "english muffins",
    "flour tortillas", "corn tortillas", "pita bread", "naan", "croissants", "dinner rolls",
    "muffins", "donuts",
  ],
  Pantry: [
    "white rice", "brown rice", "jasmine rice", "basmati rice", "spaghetti", "penne pasta",
    "elbow macaroni", "macaroni and cheese", "egg noodles", "ramen noodles", "pasta sauce",
    "marinara sauce", "tomato sauce", "diced tomatoes", "tomato paste", "chicken broth",
    "vegetable broth", "canned black beans", "canned chickpeas", "kidney beans",
    "refried beans", "canned corn", "chicken noodle soup", "tomato soup",
    "creamy peanut butter", "crunchy peanut butter", "almond butter", "grape jelly",
    "strawberry jam", "honey", "maple syrup", "all purpose flour", "granulated sugar",
    "brown sugar", "powdered sugar", "baking soda", "baking powder", "vanilla extract",
    "chocolate chips", "extra virgin olive oil", "vegetable oil", "canola oil", "cooking spray",
    "apple cider vinegar", "white vinegar", "soy sauce", "ketchup", "yellow mustard",
    "mayonnaise", "ranch dressing", "italian dressing", "hot sauce", "salsa", "bbq sauce",
    "salt", "black pepper", "garlic powder", "ground cinnamon", "chili powder",
    "rolled oats", "quinoa", "lentils", "bread crumbs",
  ],
  Breakfast: [
    "cereal", "cheerios", "frosted flakes", "granola", "instant oatmeal", "pancake mix",
    "pop tarts", "breakfast bars",
  ],
  Snacks: [
    "potato chips", "tortilla chips", "pretzels", "microwave popcorn", "crackers",
    "goldfish crackers", "saltine crackers", "chocolate chip cookies", "oreos", "granola bars",
    "trail mix", "almonds", "cashews", "peanuts", "mixed nuts", "raisins", "dark chocolate",
    "chocolate bar", "gummy bears", "fruit snacks", "rice cakes", "hummus", "beef jerky",
    "applesauce cups",
  ],
  Drinks: [
    "bottled water", "sparkling water", "ground coffee", "whole bean coffee", "k-cup pods",
    "instant coffee", "black tea bags", "green tea bags", "orange juice", "apple juice",
    "cranberry juice", "lemonade", "coca cola 12 pack", "diet coke", "pepsi", "sprite",
    "ginger ale", "gatorade", "energy drink", "kombucha", "coconut water",
  ],
  Frozen: [
    "frozen pizza", "frozen mixed vegetables", "frozen broccoli", "frozen peas",
    "frozen corn", "frozen berries", "frozen waffles", "vanilla ice cream",
    "chocolate ice cream", "frozen chicken nuggets", "frozen french fries", "frozen burritos",
    "frozen dinners", "ice pops", "ice",
  ],
  Household: [
    "paper towels", "toilet paper", "facial tissues", "trash bags", "dish soap",
    "dishwasher detergent pods", "laundry detergent", "fabric softener", "dryer sheets",
    "aluminum foil", "plastic wrap", "zip top bags", "sponges", "all purpose cleaner",
    "disinfecting wipes", "bleach", "light bulbs", "aa batteries",
  ],
  "Personal care": [
    "shampoo", "conditioner", "body wash", "bar soap", "hand soap", "toothpaste",
    "toothbrush", "mouthwash", "dental floss", "deodorant", "razors", "shaving cream",
    "sunscreen", "body lotion", "cotton swabs", "ibuprofen", "acetaminophen", "bandages",
    "multivitamin", "allergy medicine",
  ],
  "Baby & pet": [
    "diapers", "baby wipes", "baby formula", "baby food", "dry dog food", "dry cat food",
    "cat litter", "dog treats",
  ],
};

type Term = { text: string; category: string };

const TERMS: Term[] = Object.entries(TERMS_BY_CATEGORY).flatMap(([category, texts]) =>
  texts.map((text) => ({ text, category })),
);

export type Suggestion =
  | { kind: "recent"; text: string }
  | { kind: "term"; text: string; category: string };

const MAX_SUGGESTIONS = 8;
const MAX_RECENT = 3;

function normalize(text: string) {
  return text.toLowerCase().replace(/\s+/g, " ").trim();
}

/** Lower is better; null = no match. Every typed word must appear in the text. */
function score(text: string, tokens: string[]): number | null {
  const normalized = normalize(text);
  const words = normalized.split(" ");
  let total = 0;
  for (const token of tokens) {
    const index = words.findIndex((word) => word.startsWith(token));
    if (index === 0) continue; // starts the phrase: best
    if (index > 0) total += 1; // starts a later word
    else if (normalized.includes(token)) total += 3; // somewhere inside a word
    else return null;
  }
  return total;
}

export function suggestGroceries(query: string, recent: string[]): Suggestion[] {
  const typed = normalize(query);
  if (!typed) {
    return recent.slice(0, 5).map((text) => ({ kind: "recent", text }));
  }

  const tokens = typed.split(" ");
  const recentMatches: Suggestion[] = recent
    .filter((text) => normalize(text) !== typed && score(text, tokens) !== null)
    .slice(0, MAX_RECENT)
    .map((text) => ({ kind: "recent", text }));
  const shown = new Set(recentMatches.map((s) => normalize(s.text)));

  const termMatches = TERMS.map((term) => ({ term, rank: score(term.text, tokens) }))
    .filter(({ term, rank }) => rank !== null && normalize(term.text) !== typed && !shown.has(term.text))
    .sort((a, b) => a.rank! - b.rank! || a.term.text.length - b.term.text.length)
    .slice(0, MAX_SUGGESTIONS - recentMatches.length)
    .map(({ term }): Suggestion => ({ kind: "term", text: term.text, category: term.category }));

  return [...recentMatches, ...termMatches];
}
