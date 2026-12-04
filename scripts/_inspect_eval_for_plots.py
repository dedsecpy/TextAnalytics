import json
from pathlib import Path

root = Path(r"E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics\results")
base = json.loads((root / "cuad_eval_results.json").read_text(encoding="utf-8"))
print("base keys", list(base.keys()))
print("summary keys", list(base["summary"].keys()))
print("per_label", json.dumps(base["summary"]["per_label"], indent=2)[:1200])

# deep search for confusion-like structures
blob = json.dumps(base)


def find_keys(obj, needle, path=""):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if needle in k.lower():
                hits.append(p)
            hits.extend(find_keys(v, needle, p))
    elif isinstance(obj, list) and obj and path.count(".") < 4:
        hits.extend(find_keys(obj[0], needle, path + "[0]"))
    return hits


for n in ["confusion", "roc", "fpr", "tpr", "precision_recall", "scores", "y_true"]:
    print(n, find_keys(base, n)[:20])

opt = json.loads((root / "cuad_optimized_eval.json").read_text(encoding="utf-8"))
print("opt keys", list(opt.keys()))
print("opt confusion?", find_keys(opt, "confusion")[:20])
print("opt roc?", find_keys(opt, "roc")[:20])
print("opt oof keys", list(opt.get("core", {}).get("oof", {}).keys()))

up = json.loads((root / "upstream_cuad_eval" / "results.json").read_text(encoding="utf-8"))
cd = up["summary"]["clause_detection"]
print("upstream per_label keys", list(cd["per_label"].keys()))
print("termination", cd["per_label"].get("termination"))
print("liability", cd["per_label"].get("liability"))
print("confidentiality?", "confidentiality" in cd["per_label"])
