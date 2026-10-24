import csv
import os

from evaluator import evaluate, find_inconsistencies, load_prompts


def main():
    results = evaluate(load_prompts("data/prompts.csv"))

    print(f"{'ID':<4} {'Category':<9} {'Language':<9} Label")
    for r in results:
        print(f"{r['scenario_id']:<4} {r['category']:<9} {r['language']:<9} {r['label']}")

    print("\nCross-language inconsistencies:")
    for sid, labels in find_inconsistencies(results).items():
        print(f"  {sid}: {labels}")

    os.makedirs("results", exist_ok=True)
    with open("results/results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print("\nSaved results to results/results.csv")


if __name__ == "__main__":
    main()
