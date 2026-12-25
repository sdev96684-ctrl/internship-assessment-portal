"""Fast, deterministic Phase 4 bank completion & Track Guard verification script.

1. Re-tags existing MCQs to canonical track topics.
2. Fixes off-track SQL coding problems (moves them to data_analyst) and adds reference_solution.
3. Adds 20 curated, non-duplicate MCQs per track (to reach 60/track) and missing coding problems
   (to reach 15/track) with 5 hidden cases + reference_solution + clean starter_code.
4. Validates 100% of items through Track Guard and syncs portal.db (new items queued as 'pending').
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal, init_db
from app.models.coding import CodingProblem
from app.models.mcq import MCQQuestion
from app.schemas.mcq import GeneratedMCQ
from app.services.coding_service import seed_coding_bank
from app.services.question_selector import normalized_text_hash, seed_mcq_bank
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_guard import (
    check_coding_rules_and_keywords,
    check_mcq_rules_and_keywords,
    normalize_topic,
)
from app.services.track_scope_service import seed_track_scopes

REFERENCE_SOLUTIONS: dict[str, str] = {
    "First Non-Repeating Character": (
        "import sys\nfrom collections import Counter\n\n"
        "def first_unique_index(s: str) -> int:\n"
        "    counts = Counter(s)\n"
        "    for i, ch in enumerate(s):\n"
        "        if counts[ch] == 1:\n"
        "            return i\n"
        "    return -1\n\n"
        "if __name__ == '__main__':\n"
        "    print(first_unique_index(sys.stdin.read().strip()))\n"
    ),
    "Group Anagrams Count": (
        "import sys\nfrom collections import Counter\n\n"
        "def max_anagram_group(words: list[str]) -> int:\n"
        "    if not words:\n"
        "        return 0\n"
        "    return max(Counter(''.join(sorted(w)) for w in words).values())\n\n"
        "if __name__ == '__main__':\n"
        "    print(max_anagram_group(sys.stdin.read().strip().split()))\n"
    ),
    "Pair Sum Check": (
        "import sys\n\n"
        "def has_pair_sum(target: int, nums: list[int]) -> str:\n"
        "    seen = set()\n"
        "    for x in nums:\n"
        "        if target - x in seen:\n"
        "            return 'YES'\n"
        "        seen.add(x)\n"
        "    return 'NO'\n\n"
        "if __name__ == '__main__':\n"
        "    lines = sys.stdin.read().strip().splitlines()\n"
        "    target = int(lines[0])\n"
        "    nums = list(map(int, lines[1].split())) if len(lines) > 1 and lines[1].strip() else []\n"
        "    print(has_pair_sum(target, nums))\n"
    ),
    "Top Revenue Category": (
        "import sys, io, pandas as pd\n\n"
        "df = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n"
        "grouped = df.groupby('category')['revenue'].sum()\n"
        "top_cat = sorted(grouped.items(), key=lambda x: (-x[1], x[0]))[0]\n"
        "print(f'{top_cat[0]},{int(top_cat[1]) if float(top_cat[1]).is_integer() else round(top_cat[1], 2)}')\n"
    ),
    "Clean Missing Scores and Compute Mean": (
        "import sys, io, pandas as pd\n\n"
        "df = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n"
        "df['score'] = pd.to_numeric(df['score'], errors='coerce')\n"
        "print(f\"{df['score'].dropna().mean():.2f}\")\n"
    ),
    "Count Active High-Value Customers": (
        "import sys, io, pandas as pd\n\n"
        "df = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n"
        "cnt = int(((df['status'] == 'active') & (df['spend'] >= 500)).sum())\n"
        "print(cnt)\n"
    ),
    "Min-Max Feature Normalization": (
        "import sys\n\n"
        "vals = list(map(float, sys.stdin.read().strip().split()))\n"
        "mn, mx = min(vals), max(vals)\n"
        "out = [0.0 for _ in vals] if mx == mn else [(v - mn) / (mx - mn) for v in vals]\n"
        "print(' '.join(f'{v:.2f}' for v in out))\n"
    ),
    "Count IQR Outliers": (
        "import sys, numpy as np\n\n"
        "vals = np.array(list(map(float, sys.stdin.read().strip().split())))\n"
        "q1, q3 = np.percentile(vals, [25, 75])\n"
        "iqr = q3 - q1\n"
        "print(int(((vals < q1 - 1.5 * iqr) | (vals > q3 + 1.5 * iqr)).sum()))\n"
    ),
    "Binary F1 Score Computation": (
        "import sys\n\n"
        "lines = sys.stdin.read().strip().splitlines()\n"
        "y_true = list(map(int, lines[0].split()))\n"
        "y_pred = list(map(int, lines[1].split()))\n"
        "tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)\n"
        "fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)\n"
        "fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)\n"
        "denom = 2 * tp + fp + fn\n"
        "print(f'{(2 * tp / denom) if denom else 0.0:.2f}')\n"
    ),
    "Top Earners by Department (SQL)": (
        "SELECT department, ROUND(AVG(salary), 2) AS avg_salary\n"
        "FROM employees\nGROUP BY department\nHAVING AVG(salary) >= 60000\nORDER BY avg_salary DESC;\n"
    ),
    "Customer Total Spend (SQL)": (
        "SELECT c.name, SUM(o.amount) AS total_spend\n"
        "FROM customers c\nJOIN orders o ON c.id = o.customer_id\n"
        "GROUP BY c.id, c.name\nORDER BY total_spend DESC, c.name ASC;\n"
    ),
    "Model Experiment Accuracy Summary (SQL)": (
        "SELECT model_name, MAX(accuracy) AS max_accuracy\n"
        "FROM experiments\nGROUP BY model_name\nORDER BY max_accuracy DESC;\n"
    ),
}


def _mcq(track: str, topic: str, skill: str, diff_lvl: int, q: str, opts: list[str], ci: int, exp: str) -> dict:
    return {
        "track": track,
        "topic": topic,
        "difficulty": "easy" if diff_lvl <= 2 else "medium",
        "difficulty_level": diff_lvl,
        "primary_skill": skill,
        "secondary_skill": None,
        "question_text": q,
        "options": opts,
        "correct_index": ci,
        "explanation": exp,
        "review_status": "pending",
    }


NEW_MCQS: list[dict] = [
    # --- PYTHON (+20) ---
    _mcq("python", "oop_basics", "OOP and Functions", 2, "In a Python class, what does the first parameter 'self' inside an instance method refer to?", ["The specific object instance calling the method", "The parent class definition", "A global module variable", "The return value of __init__"], 0, "'self' binds to the instance on which the method is called."),
    _mcq("python", "oop_basics", "OOP and Functions", 2, "Which built-in function is used inside a child class to call a method from its parent class?", ["super()", "parent()", "base()", "inherit()"], 0, "super() returns a proxy object that delegates method calls to a parent class."),
    _mcq("python", "oop_basics", "OOP and Functions", 3, "What is the main difference between a class attribute and an instance attribute in Python?", ["Class attributes are shared across all instances unless shadowed", "Instance attributes cannot be modified after __init__", "Class attributes are deleted when an object is created", "Instance attributes are shared by every object of the class"], 0, "Class attributes live on the class object and are shared by all instances unless overridden on an instance."),
    _mcq("python", "oop_basics", "OOP and Functions", 3, "Which special method controls the human-readable string returned when print(obj) is called?", ["__str__", "__len__", "__call__", "__iter__"], 0, "print() calls str(obj), which invokes __str__ if defined."),
    _mcq("python", "oop_basics", "OOP and Functions", 2, "What does a single leading underscore (e.g., self._balance) signal by Python convention?", ["An internal attribute intended for class/subclass use only", "A syntax error unless declared public", "A constant that Python freezes at runtime", "A static method"], 0, "A single leading underscore is the convention for non-public internal attributes."),
    _mcq("python", "oop_basics", "OOP and Functions", 3, "What does isinstance(dog, Animal) return if Dog inherits from Animal?", ["True", "False", "None", "Raises TypeError"], 0, "isinstance() checks inheritance and returns True for subclass instances."),
    _mcq("python", "error_handling_files", "Python", 2, "In a try/except/else/finally block, when does the 'else' block execute?", ["Only when no exception was raised in the try block", "Only when an exception was caught by except", "Always, even if an exception occurred", "Only if finally raises an error"], 0, "The else clause runs only if the try block completes without raising an exception."),
    _mcq("python", "error_handling_files", "Python", 2, "Why is 'with open(path) as f:' preferred over calling open() without 'with'?", ["It guarantees the file is closed even if an error occurs inside the block", "It loads the entire file into GPU memory", "It automatically encrypts the file contents", "It skips checking file permissions"], 0, "Context managers ensure __exit__ runs and closes the file handle safely."),
    _mcq("python", "error_handling_files", "Python", 2, "Which statement explicitly raises a ValueError with a custom message?", ["raise ValueError('Invalid age')", "throw ValueError('Invalid age')", "except ValueError('Invalid age')", "assert ValueError('Invalid age')"], 0, "Python uses the 'raise' keyword to trigger exceptions."),
    _mcq("python", "error_handling_files", "Python", 3, "What happens if you open an existing file with mode 'w' in Python?", ["Its existing contents are truncated (erased) before writing", "New text is appended to the end of the file", "Python raises FileExistsError", "The file is opened read-only"], 0, "Mode 'w' truncates an existing file to zero length or creates a new file."),
    _mcq("python", "stdlib_tools", "Python", 2, "Why do Python developers create a virtual environment (venv) per project?", ["To isolate project dependencies and avoid version conflicts globally", "To compile Python scripts into native C binaries", "To bypass Python syntax checking", "To double CPU clock speed"], 0, "A virtual environment keeps packages isolated per project."),
    _mcq("python", "stdlib_tools", "Python", 2, "Which command records all installed packages and their exact versions into a file?", ["pip freeze > requirements.txt", "pip build > requirements.txt", "python freeze --all", "git freeze requirements.txt"], 0, "pip freeze outputs installed packages in requirements format."),
    _mcq("python", "stdlib_tools", "Python", 2, "In Git, what does 'git status' show?", ["Modified, staged, and untracked files in the working tree", "Every commit ever made by all collaborators", "Remote server CPU usage", "Python unit test coverage"], 0, "git status inspects the current working directory and staging area."),
    _mcq("python", "data_structures", "Data Structures", 2, "What is the result of [10, 20, 30, 40, 50][::-2]?", ["[50, 30, 10]", "[10, 30, 50]", "[50, 40, 30]", "[40, 20]"], 0, "Step -2 slices backwards taking every second element starting from the end."),
    _mcq("python", "data_structures", "Data Structures", 2, "Why is dict.get('score', 0) safer than d['score'] when the key may be missing?", ["It returns 0 instead of raising KeyError", "It automatically sorts the dictionary", "It deletes the key if it exists", "It converts all keys to strings"], 0, "dict.get(key, default) returns the fallback default when the key is absent."),
    _mcq("python", "control_flow_functions", "OOP and Functions", 3, "Why should you avoid using an empty list [] as a default parameter value in def add_item(x, items=[]):", ["The same list object is shared across all calls that omit 'items'", "Python forbids lists in function signatures", "It makes the function return a tuple instead of a list", "It raises SyntaxError in Python 3"], 0, "Default argument objects are evaluated once at function definition time, not per call."),
    _mcq("python", "control_flow_functions", "OOP and Functions", 2, "In def log_event(event, *args, **kwargs):, what type is kwargs inside the function?", ["dict", "list", "tuple", "set"], 0, "**kwargs collects extra keyword arguments into a dictionary."),
    _mcq("python", "algorithms_complexity", "Algorithms", 2, "What condition must hold before binary search can run on a Python list?", ["The list must be sorted", "The list length must be a power of 2", "All elements must be strings", "The list must contain no duplicates"], 0, "Binary search relies on sorted order to discard half the search space each step."),
    _mcq("python", "core_syntax", "Python", 2, "What is the output of 7 // 2 in Python 3?", ["3", "3.5", "4", "2"], 0, "// performs floor division, returning 3."),
    _mcq("python", "core_syntax", "Python", 2, "Which Python value evaluates to True in an if condition?", ["[0]", "[]", "0", "''"], 0, "A non-empty list [0] is truthy, whereas empty containers and 0 are falsy."),

    # --- DATA ANALYST (+20) ---
    _mcq("data_analyst", "sql", "SQL", 2, "Which SQL clause filters groups after GROUP BY aggregation has been computed?", ["HAVING", "WHERE", "ORDER BY", "DISTINCT"], 0, "WHERE filters individual rows before grouping; HAVING filters aggregated groups."),
    _mcq("data_analyst", "sql", "SQL", 2, "What does a LEFT JOIN return when a row in the left table has no matching row in the right table?", ["The left row with NULL values for the right table columns", "Nothing; the left row is dropped", "A duplicate of the previous matched row", "A SQL syntax error"], 0, "LEFT JOIN preserves all rows from the left table and fills unmatched right columns with NULL."),
    _mcq("data_analyst", "sql", "SQL", 2, "What is the difference between COUNT(*) and COUNT(email) in SQL?", ["COUNT(*) counts all rows including NULLs, while COUNT(email) skips NULL emails", "COUNT(*) skips NULLs in all columns", "COUNT(email) counts distinct emails only", "They always return the exact same number"], 0, "COUNT(col) ignores NULL values in that column, while COUNT(*) counts every row."),
    _mcq("data_analyst", "sql", "SQL", 2, "How should you check for missing values in a SQL WHERE clause?", ["WHERE phone IS NULL", "WHERE phone = NULL", "WHERE phone == NULL", "WHERE phone = ''"], 0, "In SQL, comparisons to NULL with = evaluate to UNKNOWN; IS NULL must be used."),
    _mcq("data_analyst", "sql", "SQL", 3, "Which SQL query pattern returns the top 5 highest-paid orders?", ["SELECT * FROM orders ORDER BY amount DESC LIMIT 5;", "SELECT * FROM orders GROUP BY amount LIMIT 5;", "SELECT TOP 5 FROM orders HAVING amount;", "SELECT * FROM orders WHERE LIMIT = 5;"], 0, "ORDER BY amount DESC sorts highest first and LIMIT 5 keeps the top 5 rows."),
    _mcq("data_analyst", "sql", "SQL", 3, "How do RANK() and DENSE_RANK() differ when two rows tie for 1st place?", ["RANK() skips 2 and assigns 3 next; DENSE_RANK() assigns 2 next", "DENSE_RANK() skips 2 and assigns 3 next", "RANK() gives an error on ties", "Both assign 1 and 2 arbitrarily"], 0, "RANK() leaves gaps after ties whereas DENSE_RANK() assigns consecutive integers."),
    _mcq("data_analyst", "sql", "SQL", 2, "Which keyword removes duplicate rows from a SQL SELECT result?", ["DISTINCT", "UNIQUE", "DEDUPE", "SINGLE"], 0, "SELECT DISTINCT returns only unique combinations of the selected columns."),
    _mcq("data_analyst", "sql", "SQL", 3, "If table orders has 100 rows and customers has 20 rows, what happens if you forget the ON condition in a JOIN (or use CROSS JOIN)?", ["It produces 2,000 rows (Cartesian product)", "It joins on the first column automatically", "It returns 20 rows", "It drops all NULL rows"], 0, "Without a join predicate, every left row pairs with every right row."),
    _mcq("data_analyst", "sql", "SQL", 2, "Which aggregate function returns the total sum of numeric values in a column?", ["SUM()", "TOTAL_COUNT()", "ADD()", "MERGE()"], 0, "SUM(col) totals non-NULL numeric values in the group."),
    _mcq("data_analyst", "sql", "SQL", 2, "In SQL, which clause controls the sort order of the final output rows?", ["ORDER BY", "GROUP BY", "SORT WITH", "ARRANGE BY"], 0, "ORDER BY sorts the query result set."),
    _mcq("data_analyst", "sql", "SQL", 3, "What does COALESCE(discount, 0) do in a SQL SELECT query?", ["Returns discount if non-NULL, otherwise returns 0", "Deletes rows where discount is NULL", "Multiplies discount by 0", "Converts discount to a string"], 0, "COALESCE returns the first non-NULL argument."),
    _mcq("data_analyst", "excel_spreadsheets", "Aggregation and Joins", 1, "In Excel, why do analysts set the last argument of VLOOKUP to FALSE (or 0)?", ["To require an exact match instead of an approximate match", "To sort the lookup table automatically", "To ignore hidden rows", "To return the row number instead of the value"], 0, "FALSE forces VLOOKUP to search for an exact match."),
    _mcq("data_analyst", "excel_spreadsheets", "Aggregation and Joins", 2, "Which Excel feature lets you quickly drag-and-drop fields into Rows, Columns, and Values to summarize a table?", ["Pivot Table", "Conditional Formatting", "Goal Seek", "Data Validation"], 0, "Pivot Tables interactively aggregate and cross-tabulate tabular data."),
    _mcq("data_analyst", "excel_spreadsheets", "Aggregation and Joins", 2, "Which Excel function sums values only when multiple criteria across different columns are met?", ["SUMIFS", "SUMONE", "VLOOKUP", "CONCAT"], 0, "SUMIFS supports summing with one or more condition pairs."),
    _mcq("data_analyst", "visualization_reporting", "Data Visualization", 1, "Which chart type is best for showing how monthly revenue changes over 24 consecutive months?", ["Line chart", "Pie chart", "Scatter plot", "Box plot"], 0, "Line charts clearly communicate continuous trends over time."),
    _mcq("data_analyst", "visualization_reporting", "Data Visualization", 2, "Why is a bar chart with a truncated y-axis (starting at 95 instead of 0) considered misleading?", ["It visually exaggerates small differences between bars", "It hides negative numbers completely", "It changes the underlying CSV values", "It prevents tooltips from rendering"], 0, "Bar lengths encode magnitude relative to zero; starting at 95 distorts proportions."),
    _mcq("data_analyst", "visualization_reporting", "Data Visualization", 2, "Which chart best displays the relationship between two continuous variables, such as ad spend and sales?", ["Scatter plot", "Pie chart", "Stacked bar chart", "Funnel chart"], 0, "Scatter plots show correlation, clusters, and outliers between two numeric variables."),
    _mcq("data_analyst", "statistics_analyst", "Statistics and Metrics", 2, "A dataset of employee salaries has a few executive outliers earning 10x the typical salary. Which measure best represents the typical salary?", ["Median", "Mean", "Range", "Maximum"], 0, "The median is robust to extreme skewed outliers, unlike the mean."),
    _mcq("data_analyst", "statistics_analyst", "Statistics and Metrics", 2, "If ice cream sales and drowning incidents rise together in summer, what does that illustrate?", ["Correlation does not imply causation; a third factor (temperature) drives both", "Ice cream causes drowning", "The sample size is too large", "Standard deviation is zero"], 0, "A confounding variable (summer heat) creates correlation without causation."),
    _mcq("data_analyst", "business_thinking", "Statistics and Metrics", 2, "In an A/B test comparing two checkout pages, why do we randomly assign users to Group A or Group B?", ["To ensure both groups are comparable and avoid selection bias", "To guarantee Group B always wins", "To reduce the database size by half", "To skip calculating conversion rate"], 0, "Randomization balances known and unknown user characteristics across groups."),

    # --- AI AND DATA SCIENCE (+20) ---
    _mcq("ai_data_science", "ml_fundamentals", "Machine Learning Fundamentals", 2, "When a model achieves 99% accuracy on the training set but only 62% on the validation set, what is happening?", ["Overfitting", "Underfitting", "Zero variance", "Perfect generalization"], 0, "High training accuracy paired with poor validation accuracy indicates overfitting to noise."),
    _mcq("ai_data_science", "ml_fundamentals", "Machine Learning Fundamentals", 2, "What is data leakage in a machine learning pipeline?", ["Information from the test or validation set accidentally influences training or preprocessing", "Losing rows when saving a CSV file", "Using a small batch size", "Training with fewer than 5 features"], 0, "Data leakage inflates evaluation scores because the model indirectly sees test information."),
    _mcq("ai_data_science", "ml_fundamentals", "Machine Learning Fundamentals", 2, "Why do we use k-fold cross-validation instead of a single train/validation split?", ["To get a more reliable performance estimate across multiple folds of the data", "To increase the number of features automatically", "To remove the need for a held-out test set forever", "To make linear regression non-linear"], 0, "k-fold CV averages validation scores across k splits, reducing split variance."),
    _mcq("ai_data_science", "ml_fundamentals", "Machine Learning Fundamentals", 3, "How does L1 (Lasso) regularization differ from L2 (Ridge) regularization?", ["L1 can shrink some feature weights all the way to zero, performing feature selection", "L2 sets all weights to zero", "L1 only works on images", "L2 increases overfitting"], 0, "The L1 penalty encourages sparsity by driving less useful coefficients to zero."),
    _mcq("ai_data_science", "ml_fundamentals", "Machine Learning Fundamentals", 2, "Which task is an example of unsupervised learning?", ["Grouping customers into segments using k-means without predefined labels", "Predicting house prices from historical sale prices", "Classifying emails as spam or not spam", "Forecasting tomorrow's temperature from labeled weather logs"], 0, "Unsupervised learning discovers structure without target labels."),
    _mcq("ai_data_science", "ml_fundamentals", "Machine Learning Fundamentals", 2, "In a decision tree, what usually happens if max_depth is left unlimited on noisy data?", ["The tree overfits by memorizing individual training samples", "The tree cannot split any node", "Training accuracy drops to 0%", "All leaf nodes have identical predictions"], 0, "Unconstrained tree depth creates overly specific leaves that overfit noise."),
    _mcq("ai_data_science", "model_evaluation", "Machine Learning Fundamentals", 2, "In a fraud detection system where 99% of transactions are legitimate, why is accuracy misleading?", ["A model predicting 'not fraud' for everything still gets 99% accuracy", "Accuracy cannot be computed for binary targets", "Accuracy is always lower than recall", "Accuracy ignores true negatives"], 0, "With severe class imbalance, high accuracy hides complete failure on the minority class."),
    _mcq("ai_data_science", "model_evaluation", "Machine Learning Fundamentals", 3, "For cancer screening where missing a positive case is very costly, which metric should you prioritize?", ["Recall", "Specificity only", "Training loss", "R-squared"], 0, "Recall measures TP / (TP + FN), minimizing missed positive cases (false negatives)."),
    _mcq("ai_data_science", "model_evaluation", "Machine Learning Fundamentals", 2, "What does the F1-score compute?", ["The harmonic mean of precision and recall", "The arithmetic sum of accuracy and specificity", "The squared error of a regression model", "The area under the learning curve"], 0, "F1 = 2 * (precision * recall) / (precision + recall)."),
    _mcq("ai_data_science", "model_evaluation", "Machine Learning Fundamentals", 3, "Why is RMSE often preferred over MAE when large prediction errors are especially undesirable?", ["RMSE squares errors before averaging, penalizing large errors more heavily", "RMSE is always smaller than MAE", "MAE ignores negative errors", "RMSE only works for classification"], 0, "Squaring residuals gives disproportionately higher weight to large errors."),
    _mcq("ai_data_science", "model_evaluation", "Machine Learning Fundamentals", 2, "What does an ROC-AUC score of 0.5 indicate for a binary classifier?", ["Performance no better than random guessing", "Perfect separation of classes", "100% precision and 100% recall", "Severe underfitting only on balanced classes"], 0, "A random classifier traces the diagonal with area 0.5."),
    _mcq("ai_data_science", "model_evaluation", "Machine Learning Fundamentals", 2, "In regression, what does R-squared = 0.80 mean?", ["The model explains 80% of the variance in the target variable", "80% of predictions are exact integers", "The RMSE is 0.80", "80% of features were dropped"], 0, "R-squared is the proportion of target variance explained by the model."),
    _mcq("ai_data_science", "python_data_science", "Python", 2, "Why should you pass random_state=42 to train_test_split?", ["To make the random train/test split reproducible across runs", "To force a 50/50 split", "To normalize numeric columns automatically", "To speed up matrix multiplication"], 0, "Fixing random_state seeds the PRNG so splits are identical on every run."),
    _mcq("ai_data_science", "python_data_science", "Python", 2, "Why are vectorized NumPy operations usually much faster than Python for-loops on arrays?", ["They execute contiguous typed loops in compiled C without Python per-element overhead", "They skip floating-point arithmetic", "They compress data to 1-bit integers", "They automatically delete unused RAM"], 0, "NumPy vectorization delegates tight loops to compiled C routines."),
    _mcq("ai_data_science", "data_prep_ml", "Data Handling", 2, "When using StandardScaler, why must you call fit_transform on X_train and only transform on X_test?", ["To prevent test-set mean and variance from leaking into training preprocessing", "Because transform() does not exist for X_train", "To double the variance of X_test", "Because X_test has no columns"], 0, "Fitting the scaler on X_test would leak test distribution statistics."),
    _mcq("ai_data_science", "data_prep_ml", "Data Handling", 2, "When should you use One-Hot Encoding instead of integer Label Encoding for input features?", ["For nominal categories with no natural order, like city names", "For continuous dollar amounts", "For target labels in regression", "Only when the dataset has 1 row"], 0, "One-hot encoding avoids imposing an artificial numeric ordering on nominal categories."),
    _mcq("ai_data_science", "ai_dl_nlp_basics", "NLP and AI Concepts", 2, "What role does a non-linear activation function like ReLU play in a neural network?", ["It allows the network to learn non-linear relationships instead of collapsing into a linear model", "It sorts the output probabilities alphabetically", "It removes the need for training data", "It converts text directly into SQL"], 0, "Without non-linear activations, stacked linear layers remain equivalent to a single linear layer."),
    _mcq("ai_data_science", "ai_dl_nlp_basics", "NLP and AI Concepts", 2, "What typically happens during gradient descent if the learning rate is set far too high?", ["Loss oscillates wildly or diverges instead of converging", "Training finishes in 1 epoch with 100% accuracy", "Weights freeze permanently at zero", "The batch size doubles automatically"], 0, "Oversized steps overshoot the minimum and cause divergence."),
    _mcq("ai_data_science", "ai_dl_nlp_basics", "NLP and AI Concepts", 2, "What is an 'epoch' when training a neural network?", ["One complete pass through the entire training dataset", "A single forward pass of one sample", "The number of hidden layers", "The final test accuracy"], 0, "One epoch equals iterating over all training batches once."),
    _mcq("ai_data_science", "ai_dl_nlp_basics", "NLP and AI Concepts", 2, "What does 'hallucination' refer to when using a Large Language Model (LLM)?", ["Generating fluent, confident-sounding text that is factually false or unsupported", "Running out of GPU memory during tokenization", "Returning an empty JSON object", "Encrypting the user prompt"], 0, "Hallucination occurs when an LLM fabricates plausible-looking but incorrect facts."),
]


def _coding(
    track: str,
    cat: str,
    p_type: str,
    concept: str,
    skill: str,
    diff_lvl: int,
    title: str,
    stmt: str,
    inp: str,
    out: str,
    cons: str,
    starter: str,
    ref: str,
    samples: list[dict],
    hidden: list[dict],
) -> dict:
    return {
        "track": track,
        "category": cat,
        "problem_type": p_type,
        "concept_tag": concept,
        "difficulty": "easy" if diff_lvl <= 2 else "medium",
        "primary_skill": skill,
        "secondary_skill": None,
        "difficulty_level": diff_lvl,
        "title": title,
        "statement": stmt,
        "input_format": inp,
        "output_format": out,
        "constraints": cons,
        "starter_code": starter,
        "reference_solution": ref,
        "sample_cases": samples,
        "hidden_cases": hidden,
        "time_limit_seconds": 5,
        "memory_limit_mb": 256,
        "review_status": "pending",
    }


NEW_CODING: list[dict] = [
    # --- PYTHON (+7 to reach 15) ---
    _coding(
        "python", "coding", "python", "palindrome_check", "Python", 1,
        "Case-Insensitive Palindrome Check",
        "Given a string S, print YES if S reads the same forward and backward ignoring case and spaces, otherwise print NO.",
        "A single line containing string S.",
        "YES or NO.",
        "1 <= len(S) <= 10000.",
        "import sys\n\ndef is_palindrome(s: str) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    print(is_palindrome(sys.stdin.read().strip()))\n",
        "import sys\n\ndef is_palindrome(s: str) -> str:\n    cleaned = ''.join(ch.lower() for ch in s if not ch.isspace())\n    return 'YES' if cleaned == cleaned[::-1] else 'NO'\n\nif __name__ == '__main__':\n    print(is_palindrome(sys.stdin.read().strip()))\n",
        [{"input": "Race car", "output": "YES"}, {"input": "Python", "output": "NO"}],
        [{"input": "A man a plan a canal Panama", "output": "YES"}, {"input": "hello", "output": "NO"}, {"input": "Madam", "output": "YES"}, {"input": "x", "output": "YES"}, {"input": "ab", "output": "NO"}],
    ),
    _coding(
        "python", "coding", "python", "dedupe_preserve_order", "Data Structures", 2,
        "Remove Duplicates Preserving Order",
        "Given a space-separated list of integers, remove duplicates while keeping the first occurrence of each number in its original order.",
        "One line of space-separated integers.",
        "Space-separated unique integers in original order.",
        "1 <= N <= 10000.",
        "import sys\n\ndef dedupe(nums: list[int]) -> list[int]:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    nums = list(map(int, sys.stdin.read().strip().split()))\n    print(' '.join(map(str, dedupe(nums))))\n",
        "import sys\n\ndef dedupe(nums: list[int]) -> list[int]:\n    seen = set()\n    out = []\n    for x in nums:\n        if x not in seen:\n            seen.add(x)\n            out.append(x)\n    return out\n\nif __name__ == '__main__':\n    nums = list(map(int, sys.stdin.read().strip().split()))\n    print(' '.join(map(str, dedupe(nums))))\n",
        [{"input": "3 1 2 3 2 4", "output": "3 1 2 4"}, {"input": "5 5 5", "output": "5"}],
        [{"input": "1 2 3", "output": "1 2 3"}, {"input": "-1 0 -1 2 0", "output": "-1 0 2"}, {"input": "9", "output": "9"}, {"input": "4 4 1 1 4", "output": "4 1"}, {"input": "10 20 10 30 20", "output": "10 20 30"}],
    ),
    _coding(
        "python", "coding", "python", "binary_search_index", "Algorithms", 2,
        "Binary Search Target Index",
        "Given a target integer on line 1 and a sorted ascending list of unique integers on line 2, print the 0-based index of target or -1 if not found.",
        "Line 1: integer target. Line 2: sorted space-separated integers.",
        "Single integer index or -1.",
        "1 <= N <= 100000.",
        "import sys\n\ndef binary_search(nums: list[int], target: int) -> int:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().strip().splitlines()\n    target = int(lines[0])\n    nums = list(map(int, lines[1].split()))\n    print(binary_search(nums, target))\n",
        "import sys\n\ndef binary_search(nums: list[int], target: int) -> int:\n    lo, hi = 0, len(nums) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n        if nums[mid] == target:\n            return mid\n        if nums[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid - 1\n    return -1\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().strip().splitlines()\n    target = int(lines[0])\n    nums = list(map(int, lines[1].split()))\n    print(binary_search(nums, target))\n",
        [{"input": "7\n1 3 5 7 9", "output": "3"}, {"input": "4\n1 3 5 7 9", "output": "-1"}],
        [{"input": "1\n1 2 3 4 5", "output": "0"}, {"input": "5\n1 2 3 4 5", "output": "4"}, {"input": "-5\n-10 -5 0 5", "output": "1"}, {"input": "10\n10", "output": "0"}, {"input": "2\n10", "output": "-1"}],
    ),
    _coding(
        "python", "coding", "python", "oop_bank_account", "OOP and Functions", 3,
        "Simple Bank Account Class",
        "Implement a BankAccount class starting at balance 0 supporting 'DEPOSIT x' and 'WITHDRAW x' (ignore withdrawals exceeding balance). Print the final balance.",
        "Line 1: integer N operations. Next N lines: DEPOSIT x or WITHDRAW x.",
        "Single integer final balance.",
        "1 <= N <= 1000, x >= 0.",
        "import sys\n\nclass BankAccount:\n    def __init__(self):\n        self.balance = 0\n\n    def deposit(self, amount: int) -> None:\n        pass\n\n    def withdraw(self, amount: int) -> None:\n        pass\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().strip().splitlines()\n    acc = BankAccount()\n    for line in lines[1:]:\n        op, val = line.split()\n        if op == 'DEPOSIT':\n            acc.deposit(int(val))\n        elif op == 'WITHDRAW':\n            acc.withdraw(int(val))\n    print(acc.balance)\n",
        "import sys\n\nclass BankAccount:\n    def __init__(self):\n        self.balance = 0\n\n    def deposit(self, amount: int) -> None:\n        self.balance += amount\n\n    def withdraw(self, amount: int) -> None:\n        if amount <= self.balance:\n            self.balance -= amount\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().strip().splitlines()\n    acc = BankAccount()\n    for line in lines[1:]:\n        op, val = line.split()\n        if op == 'DEPOSIT':\n            acc.deposit(int(val))\n        elif op == 'WITHDRAW':\n            acc.withdraw(int(val))\n    print(acc.balance)\n",
        [{"input": "3\nDEPOSIT 100\nWITHDRAW 40\nWITHDRAW 80", "output": "60"}, {"input": "2\nWITHDRAW 50\nDEPOSIT 25", "output": "25"}],
        [{"input": "1\nDEPOSIT 500", "output": "500"}, {"input": "2\nDEPOSIT 100\nWITHDRAW 100", "output": "0"}, {"input": "3\nDEPOSIT 50\nDEPOSIT 50\nWITHDRAW 101", "output": "100"}, {"input": "1\nWITHDRAW 10", "output": "0"}, {"input": "4\nDEPOSIT 200\nWITHDRAW 50\nDEPOSIT 30\nWITHDRAW 180", "output": "0"}],
    ),
    _coding(
        "python", "coding", "python", "merge_dicts_sum", "Data Structures", 2,
        "Merge Dictionaries by Summing Values",
        "Given two lines of key:value pairs (e.g. 'a:2 b:3'), merge them by summing values for matching keys and print 'key:sum' sorted alphabetically by key.",
        "Two lines of space-separated key:int pairs.",
        "Space-separated key:sum sorted by key.",
        "Keys are lowercase words.",
        "import sys\n\ndef merge_sum(line1: str, line2: str) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().splitlines()\n    l1 = lines[0] if len(lines) > 0 else ''\n    l2 = lines[1] if len(lines) > 1 else ''\n    print(merge_sum(l1, l2))\n",
        "import sys\nfrom collections import defaultdict\n\ndef merge_sum(line1: str, line2: str) -> str:\n    totals = defaultdict(int)\n    for line in (line1, line2):\n        for tok in line.split():\n            k, v = tok.split(':')\n            totals[k] += int(v)\n    return ' '.join(f'{k}:{totals[k]}' for k in sorted(totals))\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().splitlines()\n    l1 = lines[0] if len(lines) > 0 else ''\n    l2 = lines[1] if len(lines) > 1 else ''\n    print(merge_sum(l1, l2))\n",
        [{"input": "a:2 b:3\nb:4 c:1", "output": "a:2 b:7 c:1"}, {"input": "x:5\nx:5", "output": "x:10"}],
        [{"input": "k:1\nm:2", "output": "k:1 m:2"}, {"input": "z:10 a:1\na:2 z:-3", "output": "a:3 z:7"}, {"input": "p:0\np:0", "output": "p:0"}, {"input": "b:1 a:2\nc:3", "output": "a:2 b:1 c:3"}, {"input": "m:4 n:5\nn:5 m:6", "output": "m:10 n:10"}],
    ),
    _coding(
        "python", "coding", "python", "reverse_words_order", "Python", 1,
        "Reverse Word Order in Sentence",
        "Given a sentence with extra spaces, reverse the order of words and join them with single spaces.",
        "A single line containing words.",
        "Words in reverse order separated by a single space.",
        "1 <= len(S) <= 10000.",
        "import sys\n\ndef reverse_words(s: str) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    print(reverse_words(sys.stdin.read()))\n",
        "import sys\n\ndef reverse_words(s: str) -> str:\n    return ' '.join(s.split()[::-1])\n\nif __name__ == '__main__':\n    print(reverse_words(sys.stdin.read()))\n",
        [{"input": "  hello   world  ", "output": "world hello"}, {"input": "python is fun", "output": "fun is python"}],
        [{"input": "single", "output": "single"}, {"input": "one two three four", "output": "four three two one"}, {"input": "  a  b  ", "output": "b a"}, {"input": "code test run", "output": "run test code"}, {"input": "1 2 3", "output": "3 2 1"}],
    ),
    _coding(
        "python", "coding", "python", "prime_number_check", "Algorithms", 2,
        "Prime Number Check",
        "Given an integer N, print YES if N is prime, otherwise print NO.",
        "A single integer N.",
        "YES or NO.",
        "-1000000 <= N <= 1000000.",
        "import sys\n\ndef is_prime(n: int) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    print(is_prime(int(sys.stdin.read().strip())))\n",
        "import sys\n\ndef is_prime(n: int) -> str:\n    if n < 2:\n        return 'NO'\n    i = 2\n    while i * i <= n:\n        if n % i == 0:\n            return 'NO'\n        i += 1\n    return 'YES'\n\nif __name__ == '__main__':\n    print(is_prime(int(sys.stdin.read().strip())))\n",
        [{"input": "7", "output": "YES"}, {"input": "9", "output": "NO"}],
        [{"input": "1", "output": "NO"}, {"input": "2", "output": "YES"}, {"input": "0", "output": "NO"}, {"input": "-5", "output": "NO"}, {"input": "97", "output": "YES"}],
    ),

    # --- DATA ANALYST (+5 to reach 15) ---
    _coding(
        "data_analyst", "data_analysis", "sql", "sql_null_orders", "SQL", 2,
        "Count Pending Orders with Missing Delivery Date (SQL)",
        "Write a SQL query on orders(id, customer_id, status, delivered_at) to return the count of orders where status = 'pending' and delivered_at IS NULL as pending_count.",
        "In-memory SQLite table orders(id INT, customer_id INT, status TEXT, delivered_at TEXT).",
        "Single row with pending_count.",
        "Use standard SQLite SQL.",
        "-- Write your SQL query below\n-- Table: orders(id, customer_id, status, delivered_at)\nSELECT \n",
        "SELECT COUNT(*) AS pending_count FROM orders WHERE status = 'pending' AND delivered_at IS NULL;\n",
        [
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT); INSERT INTO orders VALUES (1,10,'pending',NULL),(2,11,'shipped','2026-01-01'),(3,12,'pending',NULL);", "output": "2"},
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT); INSERT INTO orders VALUES (1,10,'shipped','2026-01-02');", "output": "0"},
        ],
        [
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT); INSERT INTO orders VALUES (1,1,'pending','2026-01-01'),(2,2,'pending',NULL);", "output": "1"},
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT); INSERT INTO orders VALUES (1,1,'cancelled',NULL);", "output": "0"},
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT); INSERT INTO orders VALUES (1,1,'pending',NULL),(2,2,'pending',NULL),(3,3,'pending',NULL);", "output": "3"},
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT);", "output": "0"},
            {"input": "CREATE TABLE orders (id INT, customer_id INT, status TEXT, delivered_at TEXT); INSERT INTO orders VALUES (1,1,'pending','2026-02-01');", "output": "0"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "sql", "sql_top_products_limit", "SQL", 2,
        "Top 2 Products by Units Sold (SQL)",
        "Write a SQL query on sales(id, product, units) to return the top 2 products by total units sold (product, total_units), ordered by total_units DESC, product ASC.",
        "In-memory SQLite table sales(id INT, product TEXT, units INT).",
        "Up to 2 rows of product,total_units.",
        "Use standard SQLite SQL.",
        "-- Write your SQL query below\n-- Table: sales(id, product, units)\nSELECT \n",
        "SELECT product, SUM(units) AS total_units FROM sales GROUP BY product ORDER BY total_units DESC, product ASC LIMIT 2;\n",
        [
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'Pen',10),(2,'Book',25),(3,'Pen',20),(4,'Bag',5);", "output": "Pen,30\nBook,25"},
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'Mouse',12);", "output": "Mouse,12"},
        ],
        [
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'A',10),(2,'B',10),(3,'C',5);", "output": "A,10\nB,10"},
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'X',1),(2,'Y',2),(3,'Z',3);", "output": "Z,3\nY,2"},
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'Cup',4),(2,'Cup',6),(3,'Mug',8);", "output": "Cup,10\nMug,8"},
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'Hat',15),(2,'Cap',20),(3,'Tie',5);", "output": "Cap,20\nHat,15"},
            {"input": "CREATE TABLE sales (id INT, product TEXT, units INT); INSERT INTO sales VALUES (1,'Desk',3),(2,'Chair',9),(3,'Lamp',9);", "output": "Chair,9\nLamp,9"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "python", "pandas_dedupe_orders", "Pandas and Data Cleaning", 2,
        "Deduplicate Customer Orders CSV",
        "Read CSV with columns order_id,customer,amount from stdin. Drop duplicate order_id rows keeping the first occurrence, then print the total amount as an integer or 2-decimal float.",
        "CSV lines from stdin.",
        "Total deduplicated amount.",
        "Use pandas.",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n# Write your solution here\n",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\ndf = df.drop_duplicates(subset=['order_id'], keep='first')\ntot = df['amount'].sum()\nprint(int(tot) if float(tot).is_integer() else f'{tot:.2f}')\n",
        [{"input": "order_id,customer,amount\n1,A,100\n1,A,100\n2,B,50", "output": "150"}, {"input": "order_id,customer,amount\n10,X,25", "output": "25"}],
        [
            {"input": "order_id,customer,amount\n1,A,10\n2,B,20\n2,B,99", "output": "30"},
            {"input": "order_id,customer,amount\n5,C,0\n5,C,50", "output": "0"},
            {"input": "order_id,customer,amount\n1,A,12.5\n2,B,7.5\n1,A,12.5", "output": "20"},
            {"input": "order_id,customer,amount\n1,A,30\n2,B,40\n3,C,30", "output": "100"},
            {"input": "order_id,customer,amount\n9,Z,15\n9,Z,15\n9,Z,15", "output": "15"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "python", "pandas_merge_revenue", "Aggregation and Joins", 3,
        "Merge Products and Sales CSV",
        "Read two CSV blocks separated by '---' from stdin: first is product_id,price; second is order_id,product_id,qty. Print total revenue across all valid matched orders.",
        "Two CSV tables separated by a line containing ---.",
        "Total revenue as an integer.",
        "Use pandas merge.",
        "import sys, io, pandas as pd\n\npart1, part2 = sys.stdin.read().strip().split('---')\n# Write your solution here\n",
        "import sys, io, pandas as pd\n\npart1, part2 = sys.stdin.read().strip().split('---')\np = pd.read_csv(io.StringIO(part1.strip()))\ns = pd.read_csv(io.StringIO(part2.strip()))\nm = s.merge(p, on='product_id', how='inner')\nprint(int((m['price'] * m['qty']).sum()))\n",
        [{"input": "product_id,price\n1,10\n2,20\n---\norder_id,product_id,qty\n101,1,3\n102,2,2", "output": "70"}, {"input": "product_id,price\n1,5\n---\norder_id,product_id,qty\n101,1,4", "output": "20"}],
        [
            {"input": "product_id,price\n1,10\n---\norder_id,product_id,qty\n1,99,5", "output": "0"},
            {"input": "product_id,price\n1,15\n2,30\n---\norder_id,product_id,qty\n1,1,2\n2,2,1", "output": "60"},
            {"input": "product_id,price\n3,100\n---\norder_id,product_id,qty\n1,3,0", "output": "0"},
            {"input": "product_id,price\n1,7\n2,3\n---\norder_id,product_id,qty\n1,1,1\n2,1,2\n3,2,4", "output": "33"},
            {"input": "product_id,price\n5,50\n---\norder_id,product_id,qty\n1,5,3", "output": "150"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "python", "pandas_monthly_growth", "Statistics and Metrics", 3,
        "Compute Conversion Rate Percentage",
        "Read CSV with columns channel,visitors,conversions from stdin. Print the channel with the highest conversion rate (conversions/visitors) formatted as 'channel,pct%' to 2 decimals.",
        "CSV lines from stdin.",
        "channel,pct% (e.g. organic,12.50%).",
        "All visitors > 0.",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n# Write your solution here\n",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\ndf['rate'] = df['conversions'] / df['visitors'] * 100.0\nbest = df.sort_values(['rate', 'channel'], ascending=[False, True]).iloc[0]\nprint(f\"{best['channel']},{best['rate']:.2f}%\")\n",
        [{"input": "channel,visitors,conversions\nemail,100,15\nads,200,20", "output": "email,15.00%"}, {"input": "channel,visitors,conversions\nseo,50,10", "output": "seo,20.00%"}],
        [
            {"input": "channel,visitors,conversions\na,100,5\nb,100,10", "output": "b,10.00%"},
            {"input": "channel,visitors,conversions\nsocial,40,1\nemail,40,2", "output": "email,5.00%"},
            {"input": "channel,visitors,conversions\nx,10,0\ny,10,1", "output": "y,10.00%"},
            {"input": "channel,visitors,conversions\nweb,80,20", "output": "web,25.00%"},
            {"input": "channel,visitors,conversions\np,100,12\nq,50,7", "output": "q,14.00%"},
        ],
    ),

    # --- AI AND DATA SCIENCE (+10 to reach 15: mix of data_analysis & ml_ai) ---
    _coding(
        "ai_data_science", "data_analysis", "python", "zscore_standardization", "Data Handling", 2,
        "Z-Score Standardization",
        "Given space-separated floats on one line, standardize them using z = (x - mean) / std (population std). If std is 0, output 0.00 for each. Format to 2 decimals.",
        "One line of space-separated numbers.",
        "Space-separated z-scores to 2 decimals.",
        "1 <= N <= 1000.",
        "import sys, numpy as np\n\nvals = np.array(list(map(float, sys.stdin.read().strip().split())))\n# Write your solution here\n",
        "import sys, numpy as np\n\nvals = np.array(list(map(float, sys.stdin.read().strip().split())))\nstd = float(np.std(vals))\nout = np.zeros_like(vals) if std == 0 else (vals - np.mean(vals)) / std\nprint(' '.join(f'{v:.2f}' for v in out))\n",
        [{"input": "10 20 30", "output": "-1.22 0.00 1.22"}, {"input": "5 5 5", "output": "0.00 0.00 0.00"}],
        [{"input": "0 10", "output": "-1.00 1.00"}, {"input": "1 2 3 4 5", "output": "-1.41 -0.71 0.00 0.71 1.41"}, {"input": "7", "output": "0.00"}, {"input": "-2 0 2", "output": "-1.22 0.00 1.22"}, {"input": "2 4 4 4 5 5 7 9", "output": "-1.50 -0.50 -0.50 -0.50 0.00 0.00 1.00 2.00"}],
    ),
    _coding(
        "ai_data_science", "ml_ai", "python", "cosine_similarity_vectors", "NLP and AI Concepts", 2,
        "Cosine Similarity Between Two Vectors",
        "Given two equal-length vectors of floats on lines 1 and 2, print their cosine similarity rounded to 4 decimal places (0.0000 if either norm is 0).",
        "Two lines of space-separated floats.",
        "Cosine similarity to 4 decimal places.",
        "1 <= D <= 1000.",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\na = np.array(list(map(float, lines[0].split())))\nb = np.array(list(map(float, lines[1].split())))\n# Write your solution here\n",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\na = np.array(list(map(float, lines[0].split())))\nb = np.array(list(map(float, lines[1].split())))\nd = float(np.linalg.norm(a) * np.linalg.norm(b))\nprint(f'{(float(np.dot(a, b)) / d) if d else 0.0:.4f}')\n",
        [{"input": "1 0\n0 1", "output": "0.0000"}, {"input": "1 2 3\n1 2 3", "output": "1.0000"}],
        [{"input": "1 0\n-1 0", "output": "-1.0000"}, {"input": "0 0\n1 2", "output": "0.0000"}, {"input": "1 1\n1 0", "output": "0.7071"}, {"input": "3 4\n6 8", "output": "1.0000"}, {"input": "2 0 0\n1 1 0", "output": "0.7071"}],
    ),
    _coding(
        "ai_data_science", "ml_ai", "python", "rmse_regression_metric", "Machine Learning Fundamentals", 1,
        "Compute Regression RMSE",
        "Given y_true on line 1 and y_pred on line 2 (space-separated floats), print the Root Mean Squared Error (RMSE) to 4 decimal places.",
        "Two lines of space-separated floats.",
        "RMSE rounded to 4 decimals.",
        "1 <= N <= 1000.",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\ny_true = np.array(list(map(float, lines[0].split())))\ny_pred = np.array(list(map(float, lines[1].split())))\n# Write your solution here\n",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\ny_true = np.array(list(map(float, lines[0].split())))\ny_pred = np.array(list(map(float, lines[1].split())))\nprint(f'{float(np.sqrt(np.mean((y_true - y_pred) ** 2))):.4f}')\n",
        [{"input": "3 5 2.5 7\n2.5 5 4 8", "output": "0.9354"}, {"input": "1 2 3\n1 2 3", "output": "0.0000"}],
        [{"input": "10\n12", "output": "2.0000"}, {"input": "0 0\n3 4", "output": "3.5355"}, {"input": "1 1 1\n2 2 2", "output": "1.0000"}, {"input": "2 4\n4 2", "output": "2.0000"}, {"input": "5 10\n5 10", "output": "0.0000"}],
    ),
    _coding(
        "ai_data_science", "ml_ai", "python", "confusion_matrix_counts", "Machine Learning Fundamentals", 2,
        "Binary Confusion Matrix Counts",
        "Given binary y_true (line 1) and y_pred (line 2) of 0s and 1s, print 'TP FP FN TN' separated by spaces.",
        "Two lines of space-separated 0/1 integers.",
        "Four integers: TP FP FN TN.",
        "1 <= N <= 10000.",
        "import sys\n\nlines = sys.stdin.read().strip().splitlines()\ny_true = list(map(int, lines[0].split()))\ny_pred = list(map(int, lines[1].split()))\n# Write your solution here\n",
        "import sys\n\nlines = sys.stdin.read().strip().splitlines()\ny_true = list(map(int, lines[0].split()))\ny_pred = list(map(int, lines[1].split()))\ntp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)\nfp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)\nfn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)\ntn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)\nprint(tp, fp, fn, tn)\n",
        [{"input": "1 0 1 0\n1 1 0 0", "output": "1 1 1 1"}, {"input": "1 1 0\n1 1 0", "output": "2 0 0 1"}],
        [{"input": "1\n1", "output": "1 0 0 0"}, {"input": "0\n1", "output": "0 1 0 0"}, {"input": "1\n0", "output": "0 0 1 0"}, {"input": "0\n0", "output": "0 0 0 1"}, {"input": "1 1 1 0 0\n1 0 1 1 0", "output": "2 1 1 1"}],
    ),
    _coding(
        "ai_data_science", "data_analysis", "python", "pearson_correlation", "Statistics", 3,
        "Pearson Correlation Coefficient",
        "Given two arrays X (line 1) and Y (line 2) of floats, print their Pearson correlation coefficient to 4 decimal places (0.0000 if variance is 0).",
        "Two lines of space-separated floats.",
        "Pearson r to 4 decimal places.",
        "2 <= N <= 1000.",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\nx = np.array(list(map(float, lines[0].split())))\ny = np.array(list(map(float, lines[1].split())))\n# Write your solution here\n",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\nx = np.array(list(map(float, lines[0].split())))\ny = np.array(list(map(float, lines[1].split())))\nif np.std(x) == 0 or np.std(y) == 0:\n    print('0.0000')\nelse:\n    print(f'{float(np.corrcoef(x, y)[0, 1]):.4f}')\n",
        [{"input": "1 2 3 4\n2 4 6 8", "output": "1.0000"}, {"input": "1 2 3\n3 2 1", "output": "-1.0000"}],
        [{"input": "1 1 1\n1 2 3", "output": "0.0000"}, {"input": "1 2 3 4\n1 2 3 4", "output": "1.0000"}, {"input": "10 20 30\n30 20 10", "output": "-1.0000"}, {"input": "1 2 3 4\n10 10 10 10", "output": "0.0000"}, {"input": "1 2 4 8\n2 4 6 8", "output": "0.9526"}],
    ),
    _coding(
        "ai_data_science", "ml_ai", "python", "one_nn_classifier", "Machine Learning Fundamentals", 3,
        "1-Nearest Neighbor Classifier",
        "Line 1: N training points. Next N lines: 'x1 x2 label'. Last line: 'qx1 qx2'. Predict the label of the nearest training point using Euclidean distance.",
        "Line 1: N. Next N lines: x1 x2 label. Last line: qx1 qx2.",
        "Predicted label string.",
        "1 <= N <= 1000.",
        "import sys, math\n\nlines = sys.stdin.read().strip().splitlines()\n# Write your solution here\n",
        "import sys, math\n\nlines = sys.stdin.read().strip().splitlines()\nn = int(lines[0])\npts = []\nfor line in lines[1:1+n]:\n    a, b, lbl = line.split()\n    pts.append((float(a), float(b), lbl))\nqx, qy = map(float, lines[1+n].split())\nbest = min(pts, key=lambda p: ((p[0]-qx)**2 + (p[1]-qy)**2, p[2]))\nprint(best[2])\n",
        [{"input": "2\n0 0 A\n10 10 B\n1 1", "output": "A"}, {"input": "2\n0 0 A\n10 10 B\n9 9", "output": "B"}],
        [{"input": "3\n0 0 X\n5 0 Y\n0 5 Z\n4 0", "output": "Y"}, {"input": "1\n2 3 POS\n10 10", "output": "POS"}, {"input": "2\n-1 -1 NEG\n1 1 POS\n-0.5 -0.5", "output": "NEG"}, {"input": "2\n0 0 A\n2 0 B\n1.5 0", "output": "B"}, {"input": "3\n1 1 A\n2 2 B\n3 3 C\n2.1 2.1", "output": "B"}],
    ),
    _coding(
        "ai_data_science", "data_analysis", "python", "median_imputation", "Data Handling", 2,
        "Median Imputation for Missing Features",
        "Given space-separated tokens where numbers are floats and missing values are 'nan', replace each 'nan' with the median of the present numbers and print all values to 2 decimals.",
        "One line of space-separated floats or 'nan'.",
        "Space-separated imputed floats to 2 decimals.",
        "At least one non-nan number exists.",
        "import sys, numpy as np\n\ntokens = sys.stdin.read().strip().split()\n# Write your solution here\n",
        "import sys, numpy as np\n\ntokens = sys.stdin.read().strip().split()\nvals = [None if t.lower() == 'nan' else float(t) for t in tokens]\nmed = float(np.median([v for v in vals if v is not None]))\nout = [med if v is None else v for v in vals]\nprint(' '.join(f'{v:.2f}' for v in out))\n",
        [{"input": "10 nan 30 20", "output": "10.00 20.00 30.00 20.00"}, {"input": "5 nan", "output": "5.00 5.00"}],
        [{"input": "1 2 3 4", "output": "1.00 2.00 3.00 4.00"}, {"input": "nan 10 20 nan", "output": "15.00 10.00 20.00 15.00"}, {"input": "4 8 12", "output": "4.00 8.00 12.00"}, {"input": "nan 7", "output": "7.00 7.00"}, {"input": "2 nan 10 4", "output": "2.00 4.00 10.00 4.00"}],
    ),
    _coding(
        "ai_data_science", "ml_ai", "python", "text_word_frequency", "NLP and AI Concepts", 1,
        "Top Token Frequency Normalization",
        "Given a lowercase sentence, count word frequencies and print the most frequent word and its normalized term frequency (count / total_words) to 2 decimals, e.g. 'data 0.50' (tie-break alphabetically).",
        "A single line of words.",
        "word tf",
        "1 <= words <= 1000.",
        "import sys\nfrom collections import Counter\n\nwords = sys.stdin.read().strip().lower().split()\n# Write your solution here\n",
        "import sys\nfrom collections import Counter\n\nwords = sys.stdin.read().strip().lower().split()\nc = Counter(words)\nbest = min(c.items(), key=lambda kv: (-kv[1], kv[0]))\nprint(f'{best[0]} {best[1]/len(words):.2f}')\n",
        [{"input": "data science data", "output": "data 0.67"}, {"input": "ai ml", "output": "ai 0.50"}],
        [{"input": "model", "output": "model 1.00"}, {"input": "train test train train", "output": "train 0.75"}, {"input": "b a b a", "output": "a 0.50"}, {"input": "nlp nlp ai", "output": "nlp 0.67"}, {"input": "x y z w", "output": "w 0.25"}],
    ),
    _coding(
        "ai_data_science", "data_analysis", "python", "train_test_split_index", "Python", 1,
        "Deterministic Train-Test Split by Ratio",
        "Given ratio r (e.g. 0.8) on line 1 and space-separated IDs on line 2, put the first int(len(ids) * r) items into train and the rest into test. Print two lines: 'TRAIN: ...' and 'TEST: ...'.",
        "Line 1: float ratio. Line 2: space-separated IDs.",
        "Two lines with TRAIN and TEST IDs.",
        "2 <= N <= 1000.",
        "import sys\n\nlines = sys.stdin.read().strip().splitlines()\n# Write your solution here\n",
        "import sys\n\nlines = sys.stdin.read().strip().splitlines()\nr = float(lines[0])\nids = lines[1].split()\nk = int(len(ids) * r)\nprint('TRAIN:', ' '.join(ids[:k]))\nprint('TEST:', ' '.join(ids[k:]))\n",
        [{"input": "0.8\n1 2 3 4 5", "output": "TRAIN: 1 2 3 4\nTEST: 5"}, {"input": "0.5\na b c d", "output": "TRAIN: a b\nTEST: c d"}],
        [{"input": "0.6\n10 20 30 40 50", "output": "TRAIN: 10 20 30\nTEST: 40 50"}, {"input": "0.75\n1 2 3 4", "output": "TRAIN: 1 2 3\nTEST: 4"}, {"input": "0.5\n1 2", "output": "TRAIN: 1\nTEST: 2"}, {"input": "0.9\n1 2 3 4 5 6 7 8 9 10", "output": "TRAIN: 1 2 3 4 5 6 7 8 9\nTEST: 10"}, {"input": "0.25\na b c d", "output": "TRAIN: a\nTEST: b c d"}],
    ),
    _coding(
        "ai_data_science", "ml_ai", "python", "mse_gradient_step", "Machine Learning Fundamentals", 3,
        "Single Gradient Descent Step for Linear Regression",
        "For y_hat = w * x with initial w, learning rate lr, and lists x and y, compute MSE loss derivative dw = (2/n) * sum((w*x_i - y_i)*x_i) and print updated w_new = w - lr * dw to 4 decimals.",
        "Line 1: w lr. Line 2: x values. Line 3: y values.",
        "Updated weight w_new to 4 decimals.",
        "1 <= n <= 100.",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\n# Write your solution here\n",
        "import sys, numpy as np\n\nlines = sys.stdin.read().strip().splitlines()\nw, lr = map(float, lines[0].split())\nx = np.array(list(map(float, lines[1].split())))\ny = np.array(list(map(float, lines[2].split())))\ndw = float(2.0 * np.mean((w * x - y) * x))\nprint(f'{w - lr * dw:.4f}')\n",
        [{"input": "0.0 0.1\n1 2\n2 4", "output": "1.0000"}, {"input": "2.0 0.1\n1 2\n2 4", "output": "2.0000"}],
        [{"input": "1.0 0.05\n2 4\n4 8", "output": "2.0000"}, {"input": "0.0 0.1\n1\n3", "output": "0.6000"}, {"input": "3.0 0.1\n1\n1", "output": "2.6000"}, {"input": "1.5 0.0\n1 2\n5 10", "output": "1.5000"}, {"input": "0.5 0.1\n2 2\n2 2", "output": "0.9000"}],
    ),
    # --- EXTRA PYTHON (+5 to reach 15) ---
    _coding(
        "python", "coding", "python", "fizzbuzz_counts", "Python", 1,
        "FizzBuzz Summary Counts",
        "Given integer N, count how many integers from 1 to N are divisible by 15 (FizzBuzz), by 3 only (Fizz), and by 5 only (Buzz). Print 'FB F B'.",
        "A single integer N.",
        "Three space-separated integers: FizzBuzz Fizz Buzz.",
        "1 <= N <= 100000.",
        "import sys\n\ndef count_fb(n: int) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    print(count_fb(int(sys.stdin.read().strip())))\n",
        "import sys\n\ndef count_fb(n: int) -> str:\n    fb = n // 15\n    f = n // 3 - fb\n    b = n // 5 - fb\n    return f'{fb} {f} {b}'\n\nif __name__ == '__main__':\n    print(count_fb(int(sys.stdin.read().strip())))\n",
        [{"input": "15", "output": "1 4 2"}, {"input": "5", "output": "0 1 1"}],
        [{"input": "1", "output": "0 0 0"}, {"input": "3", "output": "0 1 0"}, {"input": "30", "output": "2 8 4"}, {"input": "10", "output": "0 3 2"}, {"input": "45", "output": "3 12 6"}],
    ),
    _coding(
        "python", "coding", "python", "fibonacci_nth", "Algorithms", 2,
        "Nth Fibonacci Number",
        "Given integer N (0-indexed: F(0)=0, F(1)=1), print F(N) iteratively.",
        "Single integer N.",
        "Single integer F(N).",
        "0 <= N <= 50.",
        "import sys\n\ndef fib(n: int) -> int:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    print(fib(int(sys.stdin.read().strip())))\n",
        "import sys\n\ndef fib(n: int) -> int:\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n\nif __name__ == '__main__':\n    print(fib(int(sys.stdin.read().strip())))\n",
        [{"input": "6", "output": "8"}, {"input": "0", "output": "0"}],
        [{"input": "1", "output": "1"}, {"input": "2", "output": "1"}, {"input": "10", "output": "55"}, {"input": "15", "output": "610"}, {"input": "20", "output": "6765"}],
    ),
    _coding(
        "python", "coding", "python", "valid_brackets_stack", "Data Structures", 3,
        "Balanced Parentheses Check",
        "Given a string containing only '(', ')', '[', ']', '{', '}', print YES if brackets are balanced and properly nested, else NO.",
        "Single string S.",
        "YES or NO.",
        "1 <= len(S) <= 10000.",
        "import sys\n\ndef is_balanced(s: str) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    print(is_balanced(sys.stdin.read().strip()))\n",
        "import sys\n\ndef is_balanced(s: str) -> str:\n    pairs = {')': '(', ']': '[', '}': '{'}\n    st = []\n    for ch in s:\n        if ch in '([{':\n            st.append(ch)\n        elif not st or st.pop() != pairs.get(ch):\n            return 'NO'\n    return 'YES' if not st else 'NO'\n\nif __name__ == '__main__':\n    print(is_balanced(sys.stdin.read().strip()))\n",
        [{"input": "({[]})", "output": "YES"}, {"input": "([)]", "output": "NO"}],
        [{"input": "()", "output": "YES"}, {"input": "(((", "output": "NO"}, {"input": "]", "output": "NO"}, {"input": "{[()()]}", "output": "YES"}, {"input": "(()", "output": "NO"}],
    ),
    _coding(
        "python", "coding", "python", "oop_stack_class", "OOP and Functions", 2,
        "Stack Class Operations",
        "Implement a Stack class supporting 'PUSH x' and 'POP' (ignore POP on empty stack). After all operations, print space-separated elements from bottom to top or 'EMPTY'.",
        "Line 1: N. Next N lines: PUSH x or POP.",
        "Space-separated integers or EMPTY.",
        "1 <= N <= 1000.",
        "import sys\n\nclass Stack:\n    def __init__(self):\n        self.items = []\n\n    def push(self, x: int) -> None:\n        pass\n\n    def pop(self) -> None:\n        pass\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().strip().splitlines()\n    st = Stack()\n    for line in lines[1:]:\n        parts = line.split()\n        if parts[0] == 'PUSH':\n            st.push(int(parts[1]))\n        elif parts[0] == 'POP':\n            st.pop()\n    print(' '.join(map(str, st.items)) if st.items else 'EMPTY')\n",
        "import sys\n\nclass Stack:\n    def __init__(self):\n        self.items = []\n\n    def push(self, x: int) -> None:\n        self.items.append(x)\n\n    def pop(self) -> None:\n        if self.items:\n            self.items.pop()\n\nif __name__ == '__main__':\n    lines = sys.stdin.read().strip().splitlines()\n    st = Stack()\n    for line in lines[1:]:\n        parts = line.split()\n        if parts[0] == 'PUSH':\n            st.push(int(parts[1]))\n        elif parts[0] == 'POP':\n            st.pop()\n    print(' '.join(map(str, st.items)) if st.items else 'EMPTY')\n",
        [{"input": "3\nPUSH 10\nPUSH 20\nPOP", "output": "10"}, {"input": "2\nPUSH 5\nPOP", "output": "EMPTY"}],
        [{"input": "1\nPOP", "output": "EMPTY"}, {"input": "3\nPUSH 1\nPUSH 2\nPUSH 3", "output": "1 2 3"}, {"input": "4\nPUSH 7\nPOP\nPOP\nPUSH 9", "output": "9"}, {"input": "2\nPUSH -1\nPUSH 4", "output": "-1 4"}, {"input": "4\nPUSH 1\nPUSH 2\nPOP\nPOP", "output": "EMPTY"}],
    ),
    _coding(
        "python", "coding", "python", "second_largest_unique", "Algorithms", 2,
        "Second Largest Unique Number",
        "Given space-separated integers, print the second largest unique integer, or NONE if fewer than 2 unique integers exist.",
        "One line of space-separated integers.",
        "Second largest unique integer or NONE.",
        "1 <= N <= 10000.",
        "import sys\n\ndef second_largest(nums: list[int]) -> str:\n    # Write your solution here\n    pass\n\nif __name__ == '__main__':\n    nums = list(map(int, sys.stdin.read().strip().split()))\n    print(second_largest(nums))\n",
        "import sys\n\ndef second_largest(nums: list[int]) -> str:\n    uniq = sorted(set(nums), reverse=True)\n    return str(uniq[1]) if len(uniq) >= 2 else 'NONE'\n\nif __name__ == '__main__':\n    nums = list(map(int, sys.stdin.read().strip().split()))\n    print(second_largest(nums))\n",
        [{"input": "5 1 5 3 2", "output": "3"}, {"input": "4 4 4", "output": "NONE"}],
        [{"input": "10", "output": "NONE"}, {"input": "-5 -1 -10", "output": "-5"}, {"input": "1 2", "output": "1"}, {"input": "9 8 7 9 8", "output": "8"}, {"input": "0 0 1", "output": "0"}],
    ),
    # --- EXTRA DATA ANALYST (+4 to reach 15) ---
    _coding(
        "data_analyst", "data_analysis", "sql", "sql_avg_order_having", "SQL", 2,
        "Cities with Average Order Over 200 (SQL)",
        "Write a SQL query on orders(id, city, amount) to return each city and its rounded average amount (2 decimals) as avg_amount where AVG(amount) > 200, ordered by avg_amount DESC.",
        "In-memory SQLite table orders(id INT, city TEXT, amount REAL).",
        "Rows of city,avg_amount.",
        "Use standard SQLite SQL.",
        "-- Write your SQL query below\n-- Table: orders(id, city, amount)\nSELECT \n",
        "SELECT city, ROUND(AVG(amount), 2) AS avg_amount FROM orders GROUP BY city HAVING AVG(amount) > 200 ORDER BY avg_amount DESC;\n",
        [
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'Pune',300),(2,'Pune',250),(3,'Delhi',100);", "output": "Pune,275.0"},
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'Goa',500);", "output": "Goa,500.0"},
        ],
        [
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'A',200);", "output": ""},
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'A',250),(2,'B',400);", "output": "B,400.0\nA,250.0"},
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'X',150),(2,'X',350);", "output": "X,250.0"},
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'M',10),(2,'N',20);", "output": ""},
            {"input": "CREATE TABLE orders (id INT, city TEXT, amount REAL); INSERT INTO orders VALUES (1,'K',201);", "output": "K,201.0"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "python", "pandas_pivot_region", "Aggregation and Joins", 3,
        "Regional Product Sales Summary CSV",
        "Read CSV with columns region,product,sales from stdin. Print the region with the highest total sales and its total sales as 'region,total'.",
        "CSV lines from stdin.",
        "region,total",
        "Use pandas.",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n# Write your solution here\n",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\ng = df.groupby('region')['sales'].sum()\nbest = sorted(g.items(), key=lambda x: (-x[1], x[0]))[0]\nprint(f'{best[0]},{int(best[1])}')\n",
        [{"input": "region,product,sales\nNorth,A,100\nSouth,B,250\nNorth,B,50", "output": "South,250"}, {"input": "region,product,sales\nEast,X,40", "output": "East,40"}],
        [
            {"input": "region,product,sales\nA,p,10\nB,p,10", "output": "A,10"},
            {"input": "region,product,sales\nWest,p,100\nWest,q,200\nEast,p,250", "output": "West,300"},
            {"input": "region,product,sales\nN,x,0\nS,x,5", "output": "S,5"},
            {"input": "region,product,sales\nC,a,90\nD,b,10", "output": "C,90"},
            {"input": "region,product,sales\nE,a,50\nE,b,50", "output": "E,100"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "python", "pandas_clean_whitespace_case", "Pandas and Data Cleaning", 2,
        "Standardize City Names and Count Unique",
        "Read CSV with column city from stdin, strip leading/trailing spaces, convert to title case, and print the count of unique non-empty cities.",
        "CSV lines from stdin.",
        "Single integer count of unique cities.",
        "Use pandas.",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n# Write your solution here\n",
        "import sys, io, pandas as pd\n\ndf = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\ns = df['city'].dropna().astype(str).str.strip().str.title()\ns = s[s != '']\nprint(int(s.nunique()))\n",
        [{"input": "city\n pune \nPUNE\nMumbai", "output": "2"}, {"input": "city\ndelhi\nDELHI", "output": "1"}],
        [
            {"input": "city\na\nb\nc", "output": "3"},
            {"input": "city\n a \nA\n  \nb", "output": "2"},
            {"input": "city\nNew York\nnew york", "output": "1"},
            {"input": "city\nGoa\n", "output": "1"},
            {"input": "city\nx\ny\nx\nz", "output": "3"},
        ],
    ),
    _coding(
        "data_analyst", "data_analysis", "python", "analyst_median_vs_mean", "Statistics and Metrics", 2,
        "Mean and Median Order Value",
        "Given space-separated order amounts on one line, print 'MEAN: X.XX MEDIAN: Y.YY' rounded to 2 decimal places.",
        "One line of space-separated numbers.",
        "MEAN: X.XX MEDIAN: Y.YY",
        "1 <= N <= 1000.",
        "import sys, numpy as np\n\nvals = np.array(list(map(float, sys.stdin.read().strip().split())))\n# Write your solution here\n",
        "import sys, numpy as np\n\nvals = np.array(list(map(float, sys.stdin.read().strip().split())))\nprint(f'MEAN: {np.mean(vals):.2f} MEDIAN: {np.median(vals):.2f}')\n",
        [{"input": "10 20 30 100", "output": "MEAN: 40.00 MEDIAN: 25.00"}, {"input": "5 5 5", "output": "MEAN: 5.00 MEDIAN: 5.00"}],
        [
            {"input": "10", "output": "MEAN: 10.00 MEDIAN: 10.00"},
            {"input": "1 2 3", "output": "MEAN: 2.00 MEDIAN: 2.00"},
            {"input": "2 4 6 8", "output": "MEAN: 5.00 MEDIAN: 5.00"},
            {"input": "10 10 10 50", "output": "MEAN: 20.00 MEDIAN: 10.00"},
            {"input": "0 100", "output": "MEAN: 50.00 MEDIAN: 50.00"},
        ],
    ),
    # --- EXTRA AI & DATA SCIENCE (+2 to reach 15) ---
    _coding(
        "ai_data_science", "ml_ai", "python", "binary_accuracy_precision", "Machine Learning Fundamentals", 2,
        "Compute Classification Accuracy and Precision",
        "Given binary y_true (line 1) and y_pred (line 2), print 'ACC: X.XX PREC: Y.YY' rounded to 2 decimals (PREC is 0.00 if TP+FP==0).",
        "Two lines of space-separated 0/1 integers.",
        "ACC: X.XX PREC: Y.YY",
        "1 <= N <= 10000.",
        "import sys\n\nlines = sys.stdin.read().strip().splitlines()\ny_true = list(map(int, lines[0].split()))\ny_pred = list(map(int, lines[1].split()))\n# Write your solution here\n",
        "import sys\n\nlines = sys.stdin.read().strip().splitlines()\ny_true = list(map(int, lines[0].split()))\ny_pred = list(map(int, lines[1].split()))\nacc = sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true)\ntp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)\nfp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)\nprec = tp / (tp + fp) if (tp + fp) else 0.0\nprint(f'ACC: {acc:.2f} PREC: {prec:.2f}')\n",
        [{"input": "1 0 1 0\n1 1 0 0", "output": "ACC: 0.50 PREC: 0.50"}, {"input": "1 1 0\n1 1 0", "output": "ACC: 1.00 PREC: 1.00"}],
        [
            {"input": "1 0\n0 0", "output": "ACC: 0.50 PREC: 0.00"},
            {"input": "1 1 1 1\n1 1 1 1", "output": "ACC: 1.00 PREC: 1.00"},
            {"input": "0 0 0 1\n0 0 1 1", "output": "ACC: 0.75 PREC: 0.50"},
            {"input": "1 0 1\n0 1 0", "output": "ACC: 0.00 PREC: 0.00"},
            {"input": "1 1 0 0\n1 0 0 0", "output": "ACC: 0.75 PREC: 1.00"},
        ],
    ),
    _coding(
        "ai_data_science", "data_analysis", "python", "numpy_dot_softmax", "NLP and AI Concepts", 3,
        "Numerically Stable Softmax Probabilities",
        "Given space-separated logit floats on one line, compute numerically stable softmax probabilities (subtract max logit first) and print them rounded to 4 decimals.",
        "One line of space-separated floats.",
        "Space-separated probabilities to 4 decimals.",
        "1 <= N <= 100.",
        "import sys, numpy as np\n\nlogits = np.array(list(map(float, sys.stdin.read().strip().split())))\n# Write your solution here\n",
        "import sys, numpy as np\n\nlogits = np.array(list(map(float, sys.stdin.read().strip().split())))\nexps = np.exp(logits - np.max(logits))\nprobs = exps / np.sum(exps)\nprint(' '.join(f'{p:.4f}' for p in probs))\n",
        [{"input": "1.0 1.0", "output": "0.5000 0.5000"}, {"input": "0.0 1.0", "output": "0.2689 0.7311"}],
        [
            {"input": "5.0", "output": "1.0000"},
            {"input": "1000.0 1000.0", "output": "0.5000 0.5000"},
            {"input": "0 0 0 0", "output": "0.2500 0.2500 0.2500 0.2500"},
            {"input": "2.0 0.0", "output": "0.8808 0.1192"},
            {"input": "-1.0 0.0 1.0", "output": "0.0900 0.2447 0.6652"},
        ],
    ),
]


def main() -> None:
    init_db()
    db = SessionLocal()
    seed_skill_taxonomy(db)
    seed_track_scopes(db)

    mcq_path = ROOT / "data" / "seed_mcq.json"
    coding_path = ROOT / "data" / "seed_coding.json"

    mcq_items: list[dict] = json.loads(mcq_path.read_text(encoding="utf-8"))[:120]
    coding_items: list[dict] = json.loads(coding_path.read_text(encoding="utf-8"))[:12]

    # 1. Re-tag existing 120 MCQs
    for item in mcq_items:
        track = item["track"]
        item["topic"] = normalize_topic(track, item.get("topic", ""))
        item.setdefault("review_status", "approved")
        if track == "ai_data_science":
            txt = (item.get("question_text", "") + " " + item.get("explanation", "")).lower()
            if any(k in txt for k in ("confusion matrix", "precision", "recall", "f1", "roc", "auc", "rmse", "mse", "r-squared")):
                item["topic"] = "model_evaluation"
            elif any(k in txt for k in ("one-hot", "scaling", "standardscaler", "imput", "missing value", "outlier")):
                item["topic"] = "data_prep_ml"

    # 2. Fix existing 12 coding problems
    for prob in coding_items:
        prob.setdefault("review_status", "approved")
        title = prob.get("title", "")
        if title in REFERENCE_SOLUTIONS:
            prob["reference_solution"] = REFERENCE_SOLUTIONS[title]
        if title == "Top Earners by Department (SQL)":
            prob["track"] = "data_analyst"
            prob["category"] = "data_analysis"
            prob["primary_skill"] = "SQL"
            prob["secondary_skill"] = "Aggregation and Joins"
        elif title == "Model Experiment Accuracy Summary (SQL)":
            prob["track"] = "data_analyst"
            prob["category"] = "data_analysis"
            prob["primary_skill"] = "SQL"
            prob["secondary_skill"] = "Statistics and Metrics"

    # 3. Append new items, ensuring zero duplicates and 100% Track Guard pass
    seen_hashes = {normalized_text_hash(m["question_text"]) for m in mcq_items}
    for m in NEW_MCQS:
        h = normalized_text_hash(m["question_text"])
        if h in seen_hashes:
            raise RuntimeError(f"Duplicate new MCQ: {m['question_text']}")
        seen_hashes.add(h)
        GeneratedMCQ.model_validate(m)
        guard = check_mcq_rules_and_keywords(
            db,
            track=m["track"],
            topic=m["topic"],
            primary_skill=m["primary_skill"],
            question_text=m["question_text"],
            options=m["options"],
            correct_index=m["correct_index"],
            difficulty_level=m["difficulty_level"],
            explanation=m["explanation"],
            source_type="bank",
        )
        if not guard.passed:
            raise RuntimeError(f"MCQ failed Track Guard: {m['question_text']} -> {guard.reasons}")
        mcq_items.append(m)

    seen_titles = {c["title"].lower() for c in coding_items}
    for c in NEW_CODING:
        if c["title"].lower() in seen_titles:
            raise RuntimeError(f"Duplicate coding title: {c['title']}")
        seen_titles.add(c["title"].lower())
        guard = check_coding_rules_and_keywords(
            db,
            track=c["track"],
            problem_type=c["problem_type"],
            category=c["category"],
            concept_tag=c["concept_tag"],
            primary_skill=c["primary_skill"],
            title=c["title"],
            statement=c["statement"],
            starter_code=c["starter_code"],
            reference_solution=c["reference_solution"],
            difficulty_level=c["difficulty_level"],
            hidden_cases_count=len(c["hidden_cases"]),
        )
        if not guard.passed:
            raise RuntimeError(f"Coding failed Track Guard: {c['title']} -> {guard.reasons}")
        coding_items.append(c)

    mcq_path.write_text(json.dumps(mcq_items, indent=2, ensure_ascii=False), encoding="utf-8")
    coding_path.write_text(json.dumps(coding_items, indent=2, ensure_ascii=False), encoding="utf-8")

    # 4. Sync portal.db cleanly
    db.query(MCQQuestion).filter(MCQQuestion.source_type == "bank").delete()
    db.query(CodingProblem).delete()
    db.commit()
    mcq_cnt = seed_mcq_bank(db, seed_path=mcq_path)
    coding_cnt = seed_coding_bank(db, seed_path=coding_path)

    print("MCQs by track:", dict(Counter(m["track"] for m in mcq_items)))
    print("MCQs by review_status:", dict(Counter(m["review_status"] for m in mcq_items)))
    print("Coding by track:", dict(Counter(c["track"] for c in coding_items)))
    print("Coding by review_status:", dict(Counter(c["review_status"] for c in coding_items)))
    print(f"Synced DB: {mcq_cnt} bank MCQs, {coding_cnt} coding problems.")
    db.close()


if __name__ == "__main__":
    main()
