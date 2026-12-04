import argparse
import json

from svrl.core import load, manifests
from svrl.validation import qualify, save_report


def main():
    parser = argparse.ArgumentParser(prog="svrl")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    demo = commands.add_parser("demo", help="print a task as the model sees it")
    demo.add_argument("environment")
    demo.add_argument("--seed", type=int, default=0)
    check = commands.add_parser("check", help="contract qualification with shortcut probes")
    check.add_argument("environment")
    check.add_argument("--cases", type=int, default=None)
    check.add_argument("--output", default="runs/contract.json")
    export = commands.add_parser("export", help="write RL training rows (JSONL)")
    export.add_argument("environment")
    export.add_argument("--split", default="train", choices=["train", "dev", "eval"])
    export.add_argument("--count", type=int, default=1000)
    export.add_argument("--start", type=int, default=0)
    export.add_argument("--out", required=True)
    export_hf = commands.add_parser("export-hf", help="every environment as a Hugging Face dataset folder")
    export_hf.add_argument("--out", required=True)
    export_hf.add_argument("--count", type=int, default=2000)
    export_hf.add_argument("--eval-count", type=int, default=None)
    export_hf.add_argument("--include-harbor", action="store_true", help="also export Harbor container tasks")
    export_hf.add_argument("--harbor-train", type=int, default=24)
    export_hf.add_argument("--harbor-eval", type=int, default=12)
    export_harbor = commands.add_parser("export-harbor", help="export Harbor container tasks + grader-audit")
    export_harbor.add_argument("environment", help="environment id or 'all'")
    export_harbor.add_argument("--out", required=True)
    export_harbor.add_argument("--train", type=int, default=84)
    export_harbor.add_argument("--eval", type=int, default=24)
    export_harbor.add_argument("--audit", action="store_true", help="run offline oracle + adversarial grader-audit")
    rollout = commands.add_parser("rollout", help="evaluate an OpenAI-compatible chat model (L1 baseline)")
    rollout.add_argument("environment")
    rollout.add_argument("--base-url", required=True)
    rollout.add_argument("--model", required=True)
    rollout.add_argument("--api-key", default="EMPTY")
    rollout.add_argument("--split", default="eval", choices=["train", "dev", "eval"])
    rollout.add_argument("--count", type=int, default=64)
    rollout.add_argument("--start", type=int, default=0)
    rollout.add_argument("--workers", type=int, default=4)
    rollout.add_argument("--max-tokens", type=int, default=2048)
    rollout.add_argument("--temperature", type=float, default=0.0)
    rollout.add_argument("--out")
    compare = commands.add_parser("compare", help="paired before/after comparison of two rollout files (L3)")
    compare.add_argument("before")
    compare.add_argument("after")
    train = commands.add_parser("train", help="small GRPO run on a typed environment (L2/L3)")
    train.add_argument("environment")
    train.add_argument("--model", required=True)
    train.add_argument("--revision", required=True)
    train.add_argument("--output-dir", required=True)
    train.add_argument("--steps", type=int, default=20)
    train.add_argument("--prompts-per-step", type=int, default=4)
    train.add_argument("--group-size", type=int, default=4)
    train.add_argument("--max-new-tokens", type=int, default=384)
    train.add_argument("--eval-cases", type=int, default=64)
    train.add_argument("--learning-rate", type=float, default=1e-6)
    train.add_argument("--seed", type=int, default=42)
    train.add_argument("--device", default="cpu")
    train.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if args.command == "list":
        print(json.dumps(manifests(), ensure_ascii=False, indent=2))
    elif args.command == "demo":
        env = load(args.environment)
        obs = env.reset(args.seed, "dev")
        print(env.public_prompt())
        if "tools" in obs:
            print("\nVerktyg: " + ", ".join(t["function"]["name"] for t in obs["tools"]))
    elif args.command == "check":
        report = save_report(args.output, {"level": "contract", "environment": args.environment,
                                           **qualify(args.environment, args.cases)})
        print(json.dumps(report, indent=2))
    elif args.command == "export":
        from svrl.export import export
        print(json.dumps(export(args.environment, args.split, args.count, args.out, args.start), indent=2))
    elif args.command == "export-hf":
        from svrl.export import export_hf
        print(json.dumps(export_hf(args.out, args.count, args.eval_count,
                                   include_harbor=args.include_harbor,
                                   harbor_train=args.harbor_train,
                                   harbor_eval=args.harbor_eval), indent=2))
    elif args.command == "export-harbor":
        from pathlib import Path
        from svrl.harbor import audit_harbor_env, export_harbor_env
        targets = [m["id"] for m in manifests()] if args.environment == "all" else [args.environment]
        results = []
        for eid in targets:
            res = export_harbor_env(eid, Path(args.out), train_count=args.train, eval_count=args.eval)
            if args.audit and not res.get("skipped"):
                res["audit"] = audit_harbor_env(Path(args.out) / "tasks" / eid, max_tasks=args.eval)
            results.append(res)
        print(json.dumps(results, ensure_ascii=False, indent=2))
    elif args.command == "rollout":
        from svrl.rollout import ChatClient, rollout
        client = ChatClient(args.base_url, args.model, args.api_key, args.temperature, args.max_tokens)
        print(json.dumps(rollout(args.environment, client, args.split, args.count, args.start, args.workers,
                                 args.out), ensure_ascii=False, indent=2))
    elif args.command == "compare":
        from svrl.rollout import compare_files
        print(json.dumps(compare_files(args.before, args.after), indent=2))
    elif args.command == "train":
        from svrl.learning import train
        report = train(args.environment, args.model, args.revision, args.output_dir, args.steps,
                       args.prompts_per_step, args.group_size, args.max_new_tokens, args.eval_cases,
                       args.learning_rate, seed=args.seed, device=args.device, threads=args.threads)
        print(json.dumps({k: report[k] for k in ("level", "l3_outcome", "paired_improvement")}, indent=2))


if __name__ == "__main__":
    main()
