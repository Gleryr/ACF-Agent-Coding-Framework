"""Run only the bundled demonstration, in an isolated temporary directory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    example = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="score-") as folder:
        run = Path(folder)
        build = run / "build"

        def acf(*args):
            subprocess.run([sys.executable, "-m", "acf", *args], cwd=run, check=True)

        acf("workspace", "create", example / "source", run / "pair")
        source = run / "pair/source"
        copy = run / "pair/candidate"
        design = [example / "design.json", "--root", source]
        acf("design", "validate", *design)
        acf("design", "review", *design, "-o", "review.md")
        # 仅模拟固定样例。实际审批必须使用用户明确确认的外部摘要。
        review = (run / "review.md").read_text("utf-8")
        token = review.strip().split("`")[-2]
        approved = [*design, "--approved-sha256", token]
        acf("design", "freeze", *approved, "-o", "frozen.json")
        common = [*approved, "--frozen", "frozen.json"]
        acf("task", "generate", *common, "-o", "tasks.json")
        subprocess.run(["cmake", "-S", example / "tests", "-B", build, "-G", "Ninja",
                        "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", f"-DSOURCE_ROOT={copy}"], check=True)
        impl = [*common, "--copy", copy, "--bodies", example / "bodies"]
        db = ["--compile-commands", build / "compile_commands.json"]
        acf("implementation", "check", *impl, *db, "-o", "preview.diff")
        acf("implementation", "apply", *impl, *db)
        acf("implementation", "verify", *impl, "--build-dir", build, "--evidence", "evidence")
        acf("handoff", "export", "--approved-sha256", token, "--frozen", "frozen.json",
            "--diff", "preview.diff", "--evidence", "evidence", "--output", "review")
        evidence = json.loads((run / "evidence/evidence.json").read_text("utf-8"))
        if len(evidence["cases"]) != 5 or set(evidence["cases"].values()) != {"通过"}:
            raise RuntimeError(evidence["cases"])
        print("Score demo: 5/5 tests passed. Temporary review package created.")


if __name__ == "__main__":
    main()
