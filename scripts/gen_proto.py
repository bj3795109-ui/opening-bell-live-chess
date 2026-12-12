"""Regenerate gRPC stubs into services/rpc (also invoked automatically if the committed stubs do not import)."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "services" / "rpc"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.check_call([sys.executable, "-m", "grpc_tools.protoc", f"-I{ROOT / 'protos'}", f"--python_out={OUT}",
                           f"--grpc_python_out={OUT}", str(ROOT / "protos" / "analysis.proto")])
    grpc_file = OUT / "analysis_pb2_grpc.py"
    text = grpc_file.read_text()
    grpc_file.write_text(re.sub(r"^import analysis_pb2 as analysis__pb2", "from . import analysis_pb2 as analysis__pb2", text, flags=re.M))
    (OUT / "__init__.py").touch()


if __name__ == "__main__":
    main()
