from collections import defaultdict

# 1. Flatten this nested dictionary into {"a.b": 1, "a.c.d": 2}
nested_dict = {"a": {"b": 1, "c": {"d": 2}}}

# 2. Deduplicate this list preserving order → [3, 1, 2, 4]
duplicated_list = [3, 1, 2, 3, 2, 4, 1]

# 3. Group by "dept" → {"eng": ["Alice", "Bob"], "sales": ["Carol"]}
employees = [
    {"dept": "eng", "name": "Alice"},
    {"dept": "eng", "name": "Bob"},
    {"dept": "sales", "name": "Carol"},
]

def flatten_dict(d, parent_key="", sep="."):
    flat = {}
    for key, value in d.items():
        new_key = f"{parent_key}{sep}{key}" if parent_key else key
        if isinstance(value,dict):
            flat.update(flatten_dict(value, new_key, sep=sep))
        else:
            flat[new_key] = value
    return flat

flattened_dict = flatten_dict(nested_dict)


deduplicated_list = list(dict.fromkeys(duplicated_list))

grouped_employees = defaultdict(list)
for employee in employees:
    grouped_employees[employee["dept"]].append(employee["name"])
    
grouped_employees = dict(grouped_employees)

print(flattened_dict)
print(deduplicated_list)
print(grouped_employees)