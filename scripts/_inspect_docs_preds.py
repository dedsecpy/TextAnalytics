import json
from pathlib import Path

root = Path(r"E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics\results")
base = json.loads((root / "cuad_eval_results.json").read_text(encoding="utf-8"))
doc0 = base["documents"][0]
print(doc0.keys())
print(json.dumps({k: doc0[k] for k in doc0 if k != "text"}, indent=2)[:2000])

opt = json.loads((root / "cuad_optimized_eval.json").read_text(encoding="utf-8"))
# look for fold predictions
print("opt.core keys", opt["core"].keys())
print(json.dumps(opt.get("notes"), indent=2)[:500])
print("plots", opt.get("plots"))

up = json.loads((root / "upstream_cuad_eval" / "results.json").read_text(encoding="utf-8"))
d0 = up["documents"][0]
print("up doc keys", d0.keys())
print("clause_scores", d0.get("clause_scores"))
print("per_label", d0.get("per_label"))
